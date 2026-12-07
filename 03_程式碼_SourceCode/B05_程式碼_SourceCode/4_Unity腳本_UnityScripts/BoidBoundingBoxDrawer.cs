// ===========================================================================
// 檔案 File：BoidBoundingBoxDrawer.cs
// 中文：舊版引擎投影框繪製（直接用 3D 座標畫框，只供除錯對照，展示用 YoloDetectionOverlay）
// English: Legacy engine-projection box drawer (debug reference only; the demo uses YoloDetectionOverlay)
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using System.Collections.Generic;

public class BoidBoundingBoxDrawer : MonoBehaviour
{
    [Header("資料來源")]
    [Tooltip("拖入 BoidManager；留空會自動尋找")]
    public BoidManager manager;

    [Header("框線外觀")]
    public Color blackFishColor = new Color(1f, 0.3f, 0.3f);   // 黑吳郭魚(尼羅)的框色（紅）
    public Color redFishColor = new Color(0.3f, 1f, 0.8f);   // 白吳郭魚(台灣鯛)的框色（青）
    public float lineWidth = 2f;

    [Header("標籤 Tag")]
    public bool showLabel = true;
    public bool labelWithBackground = true;
    public int fontSize = 12;

    [Header("框大小")]
    [Tooltip("沒有 Renderer 時，用這個世界半徑估算框大小")]
    public float fallbackRadius = 0.5f;
    [Tooltip("超過這個距離不畫框")]
    public float maxDrawDistance = 200f;

    [Header("部分裁切時的補救")]
    public float clippedMinHalfSize = 12f;
    public float clippedMaxHalfSize = 120f;

    private Camera cam;
    private Texture2D lineTex;
    private GUIStyle labelStyle;

    // ✨ 效能優化：快取每隻魚的 Renderer 引用，避免每幀 GetComponentInChildren
    private Dictionary<Boid, Renderer> rendererCache = new Dictionary<Boid, Renderer>();

    void Start()
    {
        cam = Camera.main;

        if (manager == null)
            manager = FindObjectOfType<BoidManager>();

        lineTex = new Texture2D(1, 1);
        lineTex.SetPixel(0, 0, Color.white);
        lineTex.Apply();
    }

    void OnGUI()
    {
        // ✨ 效能優化：OnGUI 每幀會被多種事件觸發(Layout、Repaint、KeyDown、MouseMove...)
        // 只在 Repaint 事件實際繪製，其他事件直接返回，可大幅降低開銷
        if (Event.current.type != EventType.Repaint) return;

        if (cam == null) cam = Camera.main;
        if (cam == null || manager == null || manager.allBoids == null) return;

        if (labelStyle == null)
        {
            labelStyle = new GUIStyle(GUI.skin.label);
            labelStyle.fontStyle = FontStyle.Bold;
            labelStyle.alignment = TextAnchor.MiddleLeft;
            labelStyle.padding = new RectOffset(4, 4, 1, 1);
        }
        labelStyle.fontSize = fontSize;

        Vector3 camPos = cam.transform.position;
        float maxDistSqr = maxDrawDistance * maxDrawDistance;

        foreach (Boid boid in manager.allBoids)
        {
            if (boid == null) continue;

            Vector3 worldPos = boid.transform.position;
            if ((worldPos - camPos).sqrMagnitude > maxDistSqr) continue;

            Rect box;
            if (!TryGetScreenRect(boid, out box)) continue;

            if (box.xMax < 0 || box.yMax < 0 ||
                box.x > Screen.width || box.y > Screen.height)
                continue;

            bool isBlack = (boid.speciesType == "black");
            Color c = isBlack ? blackFishColor : redFishColor;

            DrawRect(box, c, lineWidth);

            if (showLabel)
            {
                // 體型主題：只顯示魚種標籤（行為/壓力標籤已移除，那依賴已刪的 BoidTelemetryLogger）
                string label = isBlack ? "Black_Tilapia" : "Red_Tilapia";
                DrawLabel(box, label, c);
            }
        }
    }

    // 取得快取的 Renderer，找不到才呼叫 GetComponentInChildren
    Renderer GetCachedRenderer(Boid boid)
    {
        Renderer r;
        if (rendererCache.TryGetValue(boid, out r) && r != null) return r;
        r = boid.GetComponentInChildren<Renderer>();
        rendererCache[boid] = r;
        return r;
    }

    bool TryGetScreenRect(Boid boid, out Rect rect)
    {
        rect = new Rect();

        Renderer r = GetCachedRenderer(boid);
        Bounds b;
        if (r != null)
            b = r.bounds;
        else
            b = new Bounds(boid.transform.position, Vector3.one * fallbackRadius * 2f);

        Vector3 centerSP = cam.WorldToScreenPoint(b.center);
        if (centerSP.z < 0.1f) return false;

        Vector3 c = b.center;
        Vector3 e = b.extents;
        Vector3[] corners = new Vector3[8]
        {
            c + new Vector3(-e.x, -e.y, -e.z),
            c + new Vector3( e.x, -e.y, -e.z),
            c + new Vector3(-e.x,  e.y, -e.z),
            c + new Vector3( e.x,  e.y, -e.z),
            c + new Vector3(-e.x, -e.y,  e.z),
            c + new Vector3( e.x, -e.y,  e.z),
            c + new Vector3(-e.x,  e.y,  e.z),
            c + new Vector3( e.x,  e.y,  e.z),
        };

        float minX = float.MaxValue, minY = float.MaxValue;
        float maxX = float.MinValue, maxY = float.MinValue;
        int validCount = 0;

        for (int i = 0; i < 8; i++)
        {
            Vector3 sp = cam.WorldToScreenPoint(corners[i]);
            if (sp.z < 0.1f) continue;
            validCount++;

            float guiY = Screen.height - sp.y;
            if (sp.x < minX) minX = sp.x;
            if (sp.x > maxX) maxX = sp.x;
            if (guiY < minY) minY = guiY;
            if (guiY > maxY) maxY = guiY;
        }

        if (validCount < 4)
        {
            float dist = Vector3.Distance(cam.transform.position, b.center);
            float focalPixels = cam.pixelHeight
                / (2f * Mathf.Tan(cam.fieldOfView * 0.5f * Mathf.Deg2Rad));
            float halfPixels = (b.extents.magnitude * focalPixels) / Mathf.Max(dist, 0.1f);
            halfPixels = Mathf.Clamp(halfPixels, clippedMinHalfSize, clippedMaxHalfSize);

            float guiY = Screen.height - centerSP.y;
            rect = new Rect(centerSP.x - halfPixels, guiY - halfPixels,
                            halfPixels * 2f, halfPixels * 2f);
            return true;
        }

        rect = new Rect(minX, minY, maxX - minX, maxY - minY);
        return true;
    }

    void DrawLabel(Rect box, string text, Color boxColor)
    {
        Vector2 size = labelStyle.CalcSize(new GUIContent(text));
        Rect labelRect = new Rect(box.x, box.y - size.y, size.x, size.y);

        if (labelWithBackground)
        {
            Color prev = GUI.color;
            GUI.color = boxColor;
            GUI.DrawTexture(labelRect, lineTex);
            GUI.color = prev;
            labelStyle.normal.textColor = Color.white;
        }
        else
        {
            labelStyle.normal.textColor = boxColor;
        }

        GUI.Label(labelRect, text, labelStyle);
    }

    void DrawRect(Rect r, Color color, float width)
    {
        Color prev = GUI.color;
        GUI.color = color;
        GUI.DrawTexture(new Rect(r.x, r.y, r.width, width), lineTex);
        GUI.DrawTexture(new Rect(r.x, r.y + r.height - width, r.width, width), lineTex);
        GUI.DrawTexture(new Rect(r.x, r.y, width, r.height), lineTex);
        GUI.DrawTexture(new Rect(r.x + r.width - width, r.y, width, r.height), lineTex);
        GUI.color = prev;
    }
}