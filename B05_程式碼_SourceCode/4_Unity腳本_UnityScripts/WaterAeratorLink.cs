// ===========================================================================
// 檔案 File：WaterAeratorLink.cs
// 中文：水質連動增氧機：增氧機一直運轉（現實中不停機）；每 5 秒讀專題後端的水質，溶氧不足時加到全速增氧，回升後回到常態轉速
// English: Water-quality → aerator link: the aerator always runs; polls the backend water data every 5 s, boosts to full power when dissolved oxygen is low and returns to normal load after recovery
// 執行／位置 Usage：Unity 專案 Assets/Script；掛在「發電機」物件上（與 GeneratorPower 同一個物件）
// ===========================================================================
using System.Collections;
using UnityEngine;
using UnityEngine.Networking;

/// <summary>
/// 水質 → 增氧機 連動（感測 → 判斷 → 動作）
///
/// 資料來源：專題後端 GET /api/water（現場監測站每 10 秒送一筆；監測站沒開時後端自己模擬）
/// 現實中魚塭的增氧機是 24 小時運轉、不停機的，因此本腳本：
///   1. Play 後自動啟動增氧機，並以常態負載 normalLoad（預設 60%）運轉
///   2. 萬一被關掉（例如按 G），keepRunningDelay 秒後自動重新啟動
/// 依水質調整負載（與監測站 devices/water.py 相同的溶氧界線）：
///   溶氧 &lt; boostBelow（5 mg/L，注意以下）→ 全速增氧 boostLoad（100%）
///   溶氧 ≥ normalAbove（5.5 mg/L）        → 回到常態負載（多留 0.5 的緩衝，避免在 5 附近一直切換）
///
/// 畫面：左上發電機儀表下方顯示目前水質與自動控制狀態；可選擇在池邊放一根探棒（probe），
///       探棒上方會浮一個小看板顯示溶氧、pH、水溫（OnGUI 只畫在螢幕上，不會進到 YOLOv8 擷取的畫面）
///
/// 用法：
///   1. 不用手動掛：按 Play 時會自動掛到場景裡的發電機（GeneratorPower）；也可以手動 Add Component 調整參數
///   2. backendUrl 與 BatchExperiment 相同（預設 http://localhost:5000）
///   3. 可選：probe 指定池邊探棒物件（一根細圓柱即可），看板會跟著它
///   4. 展示：監測站網頁「水質」頁按「溶氧不足」→ 約 30 秒後溶氧低於 5，增氧機加速到全速；按「正常」→ 回升後回到常態轉速
/// </summary>
[RequireComponent(typeof(GeneratorPower))]
public class WaterAeratorLink : MonoBehaviour
{
    [Header("專題後端")]
    public string backendUrl = "http://localhost:5000";
    public float pollSeconds = 5f;

    [Header("增氧機運轉（一直轉，不停機）")]
    [Range(0.2f, 1f)] public float normalLoad = 0.6f;   // 常態負載（約 60 RPM）
    [Range(0.2f, 1f)] public float boostLoad = 1f;      // 溶氧不足時全速（約 100 RPM）
    public float keepRunningDelay = 3f;                 // 被關掉後幾秒自動重新啟動

    [Header("依溶氧自動調整（mg/L）")]
    public bool autoControl = true;
    public float boostBelow = 5.0f;   // 低於此值：全速增氧
    public float normalAbove = 5.5f;  // 回升到此值以上：回到常態負載
    public KeyCode autoToggleKey = KeyCode.H;   // 切換「依溶氧自動調整」開／關（關閉時維持常態負載）

    [Header("畫面")]
    public bool showPanel = true;
    public Transform probe;           // 可選：池邊水質探棒，上方顯示讀數看板
    public Vector3 labelOffset = new Vector3(0f, 0.6f, 0f);

    // ---- 後端回傳（只取需要的欄位）----
    [System.Serializable] class Latest { public float do_mgl; public float ph; public float temp_c; public string time; }
    [System.Serializable] class Eval { public string status; public string label; public bool stop_feed; public string advice; }
    [System.Serializable] class WaterResp { public Latest latest; public Eval eval; public bool live; public string origin; }

    GeneratorPower gen;
    WaterResp last;
    bool online;
    bool boost;                       // 目前是否全速增氧
    float offSince = -1f;             // 增氧機被關掉的時間
    string action = "增氧機常態運轉";

    // 自動安裝：按 Play 時，場景裡的發電機（GeneratorPower）若還沒掛本腳本，就自動掛上（不用手動 Add Component）
    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    static void AutoInstall()
    {
        foreach (var g in Object.FindObjectsOfType<GeneratorPower>())
            if (g.GetComponent<WaterAeratorLink>() == null)
            {
                g.gameObject.AddComponent<WaterAeratorLink>();
                Debug.Log("[水質連動] 已自動掛到 " + g.name);
            }
    }

    void Start()
    {
        gen = GetComponent<GeneratorPower>();
        gen.SetLoad(normalLoad);
        gen.StartGenerator();         // 一開始就運轉
        StartCoroutine(Poll());
    }

    void Update()
    {
        if (Input.GetKeyDown(autoToggleKey))
        {
            autoControl = !autoControl;
            if (!autoControl) { boost = false; gen.SetLoad(normalLoad); }
            action = autoControl ? "依溶氧自動調整：開" : "依溶氧自動調整：關（維持常態轉速）";
        }
        // 增氧機不停機：被關掉（例如按 G）就在幾秒後自動重新啟動
        if (gen.state == GeneratorPower.State.Off)
        {
            if (offSince < 0f) offSince = Time.time;
            else if (Time.time - offSince > keepRunningDelay)
            {
                gen.StartGenerator(); offSince = -1f;
                action = "增氧機不可停機 → 自動重新啟動";
            }
        }
        else offSince = -1f;
    }

    IEnumerator Poll()
    {
        var wait = new WaitForSeconds(pollSeconds);
        while (true)
        {
            using (var req = UnityWebRequest.Get(backendUrl + "/api/water?minutes=5"))
            {
                req.timeout = 4;
                yield return req.SendWebRequest();
                online = req.result == UnityWebRequest.Result.Success;
                if (online)
                {
                    try { last = JsonUtility.FromJson<WaterResp>(req.downloadHandler.text); }
                    catch { last = null; }
                    if (last != null && last.latest != null && !string.IsNullOrEmpty(last.latest.time)) Decide(last.latest.do_mgl);
                }
            }
            yield return wait;
        }
    }

    void Decide(float doMgl)
    {
        if (!autoControl) return;
        bool want = boost;
        if (doMgl < boostBelow) want = true;
        else if (doMgl >= normalAbove) want = false;
        if (want == boost) return;                 // 沒有改變：不重複下指令
        boost = want;
        gen.SetLoad(boost ? boostLoad : normalLoad);
        action = boost ? $"溶氧 {doMgl:F1} mg/L 不足 → 全速增氧 {boostLoad * 100:F0}%"
                       : $"溶氧 {doMgl:F1} mg/L 已回升 → 常態運轉 {normalLoad * 100:F0}%";
        Debug.Log("[水質連動] " + action);
    }

    // ================================================================ 畫面
    static string Hex(string status) => status == "danger" ? "#ff5a5a" : status == "warn" ? "#ffb347" : "#33ff66";

    void OnGUI()
    {
        if (!showPanel) return;
        var s = new GUIStyle(GUI.skin.label) { richText = true, fontSize = 14 };
        GUI.Box(new Rect(10, 150, 240, 92), "");
        if (!online || last == null || last.latest == null || string.IsNullOrEmpty(last.latest.time))
        {
            GUI.Label(new Rect(18, 154, 230, 22), "<b>水質</b>  <color=#ffaa22>讀不到後端</color>", s);
            GUI.Label(new Rect(18, 176, 230, 22), backendUrl + "/api/water", s);
        }
        else
        {
            var L = last.latest;
            string st = last.eval != null ? $"<color={Hex(last.eval.status)}>{last.eval.label}</color>" : "";
            string src = last.origin == "pi" ? "監測站" : "後端模擬";
            GUI.Label(new Rect(18, 154, 230, 22), $"<b>水質</b>  {st}  <size=11>{src}</size>", s);
            GUI.Label(new Rect(18, 176, 230, 22), $"溶氧 {L.do_mgl,4:F1} mg/L   pH {L.ph:F2}", s);
            GUI.Label(new Rect(18, 196, 230, 22), $"水溫 {L.temp_c,4:F1} °C   增氧 {(boost ? "<color=#ffb347>全速</color>" : "常態")}  [{autoToggleKey}]{(autoControl ? "" : " 手動")}", s);
        }
        var a = new GUIStyle(s) { fontSize = 12, wordWrap = true };
        GUI.Label(new Rect(18, 216, 230, 24), action, a);

        // 池邊探棒上方的小看板
        if (probe != null && Camera.main != null && last != null && last.latest != null && !string.IsNullOrEmpty(last.latest.time))
        {
            Vector3 p = Camera.main.WorldToScreenPoint(probe.position + labelOffset);
            if (p.z > 0)
            {
                var r = new Rect(p.x - 75, Screen.height - p.y - 44, 150, 44);
                GUI.Box(r, "");
                var c = new GUIStyle(s) { alignment = TextAnchor.MiddleCenter, fontSize = 13 };
                string col = last.eval != null ? Hex(last.eval.status) : "#ffffff";
                GUI.Label(new Rect(r.x, r.y + 2, r.width, 20), $"<color={col}>DO {last.latest.do_mgl:F1} mg/L</color>", c);
                GUI.Label(new Rect(r.x, r.y + 22, r.width, 20), $"pH {last.latest.ph:F2}  {last.latest.temp_c:F1}°C", c);
            }
        }
    }
}
