// ===========================================================================
// 檔案 File：FishGeom.cs
// 中文：魚隻幾何工具：投影框、真實體長、側面判定（多支腳本共用）
// English: Fish geometry helpers: projected boxes, true body length and side-view test (shared by several scripts)
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;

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
        foreach (var r in fish.GetComponentsInChildren<Renderer>())
        {
            if (r == null || r is ParticleSystemRenderer || r is LineRenderer) continue;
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
        if (bake == null) bake = new Mesh();
        float minX = float.MaxValue, minY = float.MaxValue, maxX = float.MinValue, maxY = float.MinValue;
        int n = 0;
        foreach (var r in fish.GetComponentsInChildren<Renderer>())
        {
            if (r == null || !r.enabled || !r.gameObject.activeInHierarchy) continue;
            Vector3[] v; Matrix4x4 m;
            if (r is SkinnedMeshRenderer smr && smr.sharedMesh != null)
            {
                smr.BakeMesh(bake, true);
                v = bake.vertices;
                m = Matrix4x4.TRS(smr.transform.position, smr.transform.rotation, Vector3.one);
            }
            else if (r is MeshRenderer)
            {
                var mf = r.GetComponent<MeshFilter>();
                if (mf == null || mf.sharedMesh == null) continue;
                v = mf.sharedMesh.vertices;
                m = r.transform.localToWorldMatrix;
            }
            else continue;
            int step = Mathf.Max(1, v.Length / maxVerts);
            for (int i = 0; i < v.Length; i += step)
            {
                Vector3 sp = cam.WorldToScreenPoint(m.MultiplyPoint3x4(v[i]));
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
        if (bake == null) bake = new Mesh();
        Transform t = fish.transform;
        Vector3[] axes = { t.forward, t.right, t.up };
        float[] lo = { float.MaxValue, float.MaxValue, float.MaxValue };
        float[] hi = { float.MinValue, float.MinValue, float.MinValue };
        int n = 0;
        foreach (var r in fish.GetComponentsInChildren<Renderer>())
        {
            if (r == null || !r.enabled || !r.gameObject.activeInHierarchy) continue;
            Vector3[] v; Matrix4x4 m;
            if (r is SkinnedMeshRenderer smr && smr.sharedMesh != null)
            {
                smr.BakeMesh(bake, true);
                v = bake.vertices;
                m = Matrix4x4.TRS(smr.transform.position, smr.transform.rotation, Vector3.one);
            }
            else if (r is MeshRenderer)
            {
                var mf = r.GetComponent<MeshFilter>();
                if (mf == null || mf.sharedMesh == null) continue;
                v = mf.sharedMesh.vertices;
                m = r.transform.localToWorldMatrix;
            }
            else continue;
            int step = Mathf.Max(1, v.Length / maxVerts);
            for (int i = 0; i < v.Length; i += step)
            {
                Vector3 w = m.MultiplyPoint3x4(v[i]);
                for (int k = 0; k < 3; k++)
                {
                    float d = Vector3.Dot(w, axes[k]);
                    if (d < lo[k]) lo[k] = d;
                    if (d > hi[k]) hi[k] = d;
                }
                n++;
            }
        }
        if (n == 0) return ModelLength(fish);
        return Mathf.Max(hi[0] - lo[0], Mathf.Max(hi[1] - lo[1], hi[2] - lo[2]));
    }
}
