// ===========================================================================
// 檔案 File：FishGeom.cs
// 中文：魚隻幾何工具：投影框、真實體長、側面判定（多支腳本共用）
// English: Fish geometry helpers: projected boxes, true body length and side-view test (shared by several scripts)
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using System.Collections.Generic;

/// <summary>
/// 魚隻幾何共用工具（SizeEstimator / YoloDetectionOverlay / YoloDatasetCapture 共用）
///
/// worldScale：Unity 1 單位 = 幾公尺。場景裡的魚模型約 0.65~1.0 單位長，
///             若 1 單位 = 1 m，魚會變成 65~100 cm（真實吳郭魚約 20~35 cm）。
///             設 0.32 → 魚身 21~33 cm，體重 100~700 g，符合養殖吳郭魚規格。
///             深度與真實體長「同時」乘這個比例，針孔模型估出的體長才會一致。
/// </summary>
public static class FishGeom
{
    public const float DefaultWorldScale = 0.32f;

    // ---- 效能：重複使用的頂點緩衝與每尾魚的 Renderer 快取（舊版每次呼叫都 new 陣列，100 尾魚每幀會產生大量垃圾 → 畫面頓一下）
    static readonly List<Vector3> vbuf = new List<Vector3>(4096);
    static readonly Dictionary<int, Renderer[]> rendCache = new Dictionary<int, Renderer[]>();
    static Renderer[] Rends(Component fish)
    {
        int id = fish.GetInstanceID();
        if (!rendCache.TryGetValue(id, out var rs) || rs == null)
        {
            if (rendCache.Count > 4000) { rendCache.Clear(); shapeCache.Clear(); }   // 批次實驗反覆換魚群時避免快取無限長大
            rs = fish.GetComponentsInChildren<Renderer>(true);
            rendCache[id] = rs;
        }
        return rs;
    }
    /// <summary>取得 Renderer 目前姿態的頂點（世界座標由 m 轉換）；SkinnedMesh 先 BakeMesh。成功回 true，頂點放在 vbuf</summary>
    static bool LoadVerts(Renderer r, ref Mesh bake, out Matrix4x4 m)
    {
        m = Matrix4x4.identity;
        if (r == null || !r.enabled || !r.gameObject.activeInHierarchy) return false;
        if (r is SkinnedMeshRenderer smr && smr.sharedMesh != null)
        {
            if (bake == null) bake = new Mesh();
            smr.BakeMesh(bake, true);
            bake.GetVertices(vbuf);
            m = Matrix4x4.TRS(smr.transform.position, smr.transform.rotation, Vector3.one);
            return vbuf.Count > 0;
        }
        if (r is MeshRenderer)
        {
            var mf = r.GetComponent<MeshFilter>();
            if (mf == null || mf.sharedMesh == null) return false;
            mf.sharedMesh.GetVertices(vbuf);
            m = r.transform.localToWorldMatrix;
            return vbuf.Count > 0;
        }
        return false;
    }

    // ---- 顯示用快取外形：每尾魚每 0.25 秒取樣一次魚身頂點（存成魚本身座標），每幀只做投影
    class Shape { public Vector3[] pts; public int n; public float t = -99f; }
    static readonly Dictionary<int, Shape> shapeCache = new Dictionary<int, Shape>();
    /// <summary>畫框用的快速投影框（螢幕像素，Unity 左下原點）。外形每 refresh 秒更新一次，
    /// 位置與轉向每幀即時 → 框黏著魚走，但不用每幀 BakeMesh（量測／真值仍用 ScreenRect 精確計算）</summary>
    public static bool ScreenRectCached(Component fish, Camera cam, out Rect rect, float refresh = 0.25f)
    {
        rect = default;
        int id = fish.GetInstanceID();
        if (!shapeCache.TryGetValue(id, out var sh)) { sh = new Shape { pts = new Vector3[160] }; shapeCache[id] = sh; }
        Transform ft = fish.transform;
        if (Time.time - sh.t > refresh || sh.n == 0)
        {
            sh.n = 0; sh.t = Time.time;
            Mesh tmp = cacheBake;
            var rs = Rends(fish);
            int perR = Mathf.Max(1, sh.pts.Length / Mathf.Max(1, rs.Length));
            foreach (var r in rs)
            {
                if (!LoadVerts(r, ref tmp, out Matrix4x4 m)) continue;
                int step = Mathf.Max(1, vbuf.Count / perR);
                for (int i = 0; i < vbuf.Count && sh.n < sh.pts.Length; i += step)
                    sh.pts[sh.n++] = ft.InverseTransformPoint(m.MultiplyPoint3x4(vbuf[i]));
            }
            cacheBake = tmp;
        }
        if (sh.n == 0) return false;
        Matrix4x4 l2w = ft.localToWorldMatrix;
        float minX = float.MaxValue, minY = float.MaxValue, maxX = float.MinValue, maxY = float.MinValue;
        for (int i = 0; i < sh.n; i++)
        {
            Vector3 sp = cam.WorldToScreenPoint(l2w.MultiplyPoint3x4(sh.pts[i]));
            if (sp.z < cam.nearClipPlane) return false;
            if (sp.x < minX) minX = sp.x; if (sp.x > maxX) maxX = sp.x;
            if (sp.y < minY) minY = sp.y; if (sp.y > maxY) maxY = sp.y;
        }
        rect = Rect.MinMaxRect(minX, minY, maxX, maxY);
        return true;
    }
    static Mesh cacheBake;

    static Mesh GetMesh(Renderer r)
    {
        if (r is SkinnedMeshRenderer s) return s.sharedMesh;
        if (r is MeshRenderer)
        {
            var mf = r.GetComponent<MeshFilter>();
            return mf != null ? mf.sharedMesh : null;
        }
        return null;
    }

    /// <summary>魚模型實際身長（Unity 單位）：網格本地包圍盒最長軸 × 縮放，與游動方向無關</summary>
    public static float ModelLength(Component fish)
    {
        float best = 0f;
        foreach (var r in Rends(fish))
        {
            if (r == null || !r.gameObject.activeInHierarchy || r is ParticleSystemRenderer || r is LineRenderer) continue;
            Mesh m = GetMesh(r);
            if (m == null) continue;
            Vector3 sz = Vector3.Scale(m.bounds.size, r.transform.lossyScale);
            best = Mathf.Max(best, Mathf.Max(Mathf.Abs(sz.x), Mathf.Max(Mathf.Abs(sz.y), Mathf.Abs(sz.z))));
        }
        return best;
    }

    /// <summary>魚的游動方向（世界座標）</summary>
    public static Vector3 Heading(Boid b)
    {
        return b.velocity.sqrMagnitude > 1e-4f ? b.velocity.normalized : b.transform.forward;
    }

    /// <summary>是否「側面」朝向相機：魚身與成像平面接近平行（游動方向與相機光軸夾角接近 90°，|cos| 小於門檻）
    /// ※ 用光軸而不是「相機→魚」的視線：針孔公式 體長 = 框寬 × 深度 ÷ 焦距 只對「平行成像平面」的物體成立；
    ///    若以視線為準，畫面邊緣的魚會被放大 1/cos(偏角)，體長系統性高估 10~15%。</summary>
    public static bool IsSideView(Boid b, Camera cam, float maxCos)
    {
        return Mathf.Abs(Vector3.Dot(Heading(b), cam.transform.forward)) <= maxCos;
    }

    /// <summary>投影魚模型頂點 → 螢幕像素框（Unity 左下原點）。有頂點在鏡頭後方回 false</summary>
    public static bool ScreenRect(Component fish, Camera cam, ref Mesh bake, out Rect rect, int maxVerts = 300)
    {
        rect = default;
        float minX = float.MaxValue, minY = float.MaxValue, maxX = float.MinValue, maxY = float.MinValue;
        int n = 0;
        foreach (var r in Rends(fish))
        {
            if (!LoadVerts(r, ref bake, out Matrix4x4 m)) continue;
            int step = Mathf.Max(1, vbuf.Count / maxVerts);
            for (int i = 0; i < vbuf.Count; i += step)
            {
                Vector3 sp = cam.WorldToScreenPoint(m.MultiplyPoint3x4(vbuf[i]));
                if (sp.z < cam.nearClipPlane) return false;
                minX = Mathf.Min(minX, sp.x); maxX = Mathf.Max(maxX, sp.x);
                minY = Mathf.Min(minY, sp.y); maxY = Mathf.Max(maxY, sp.y);
                n++;
            }
        }
        if (n == 0) return false;
        rect = Rect.MinMaxRect(minX, minY, maxX, maxY);
        return true;
    }

    /// <summary>魚「畫面上實際呈現」的身長（Unity 單位）：用與 ScreenRect 相同的世界座標頂點
    /// （SkinnedMesh 先 BakeMesh，含骨架縮放與擺尾姿態），取沿魚本身三個軸向的最大跨距。
    /// 比 ModelLength（網格原始包圍盒 × 縮放）更貼近渲染結果 → 真值與偵測框量的是同一條魚。</summary>
    public static float WorldLength(Component fish, ref Mesh bake, int maxVerts = 600)
    {
        Transform t = fish.transform;
        Vector3 a0 = t.forward, a1 = t.right, a2 = t.up;
        float lo0 = float.MaxValue, lo1 = float.MaxValue, lo2 = float.MaxValue;
        float hi0 = float.MinValue, hi1 = float.MinValue, hi2 = float.MinValue;
        int n = 0;
        foreach (var r in Rends(fish))
        {
            if (!LoadVerts(r, ref bake, out Matrix4x4 m)) continue;
            int step = Mathf.Max(1, vbuf.Count / maxVerts);
            for (int i = 0; i < vbuf.Count; i += step)
            {
                Vector3 w = m.MultiplyPoint3x4(vbuf[i]);
                float d0 = Vector3.Dot(w, a0), d1 = Vector3.Dot(w, a1), d2 = Vector3.Dot(w, a2);
                if (d0 < lo0) lo0 = d0; if (d0 > hi0) hi0 = d0;
                if (d1 < lo1) lo1 = d1; if (d1 > hi1) hi1 = d1;
                if (d2 < lo2) lo2 = d2; if (d2 > hi2) hi2 = d2;
                n++;
            }
        }
        if (n == 0) return ModelLength(fish);
        return Mathf.Max(hi0 - lo0, Mathf.Max(hi1 - lo1, hi2 - lo2));
    }
}
