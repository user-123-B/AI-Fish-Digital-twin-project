// ===========================================================================
// 檔案 File：generatorpower.cs
// 中文：發電機→電纜→水車增氧機的通電效果（啟動、震動、指示燈、引擎聲、電流光點、儀表）
// English: Generator → cable → paddle-wheel aerator power effects (start-up, vibration, lamps, sound, current particles, meters)
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using System.Collections;
using System.Collections.Generic;

/// <summary>
/// 發電機 → 電纜 → 水車增氧機：讓「通電」看起來是真的
///
/// 真實感來自很多小回饋同時發生：
///   1. 啟動過程：按 space → 點火咳兩下（聲音頓、機身抖）→ 轉速慢慢爬升；關機時水車靠慣性慢慢停
///   2. 機身震動：轉越快抖越細越快（Perlin 雜訊，不是隨機亂跳）
///   3. 指示燈：熄滅=暗紅、啟動中=琥珀閃爍、運轉=綠燈常亮（自發光材質，搭配 Bloom 會發光）
///   4. 引擎聲：沒有音檔也會響（程式合成：基頻 + 諧波 + 雜音），音高與音量跟著轉速
///   5. 排氣煙：煙量跟負載走（沒指定會自動產生一個）
///   6. 電纜電流：電纜下垂成弧形，一顆顆光點沿電纜從發電機流向水車，電越強流越快越亮
///   7. 水車：由電力帶動，有慣性；可接水花粒子，轉越快水花越多
///   8. 儀表：畫面左上顯示電壓 / 電流 / 功率 / 轉速（電壓有微小擾動，像真的電表）
///   ※ 本腳本只負責場景中的增氧機演出，不回報後端（專題聚焦於魚隻體型估測）
///
/// 用法：
///   1. 掛在「發電機」物件上
///   2. 指定 wheel（水車要轉的那個物件）與 wheelAxis（它的旋轉軸，通常是 X 或 Z）
///   3. 指定 cableStart（發電機出線點）、cableEnd（水車馬達接線點）—— 各放一個空物件即可
///   4. 指定 indicatorLights（指示燈的 Renderer，可多個）
///   5. 可選：exhaustPoint（排氣口）、splash（水花粒子）、engineClip / startClip（真實音檔）、rotor（發電機風扇）
///   6. 按 Play，按 G 開關發電機
///   ※ 原本讓水車轉的腳本請先關掉，改由本腳本依電力帶動
///   ※ 想要燈和電流「會發光」：URP 加 Global Volume → Bloom（Intensity 1~2, Threshold 0.9）
///   ※ 若專案只用新版 Input System：Project Settings → Player → Active Input Handling 改成 Both
/// </summary>
public class GeneratorPower : MonoBehaviour
{
    public enum State { Off, Cranking, Running, Stopping }

    [Header("控制")]
    public KeyCode toggleKey = KeyCode.G;
    public bool startOnPlay = false;
    [Tooltip("運轉負載 0.2~1：增氧機常態運轉用較低負載，溶氧不足時提高到 1（全速）；可由 WaterAeratorLink 依水質調整")]
    [Range(0.2f, 1f)] public float runLevel = 1f;

    [Header("水車增氧機")]
    public Transform wheel;
    public Vector3 wheelAxis = Vector3.right;
    [Tooltip("滿載時水車轉速（RPM）；實際增氧水車約 60~110 RPM")]
    public float wheelMaxRpm = 100f;
    [Tooltip("加速時間常數（秒）：越大起步越慢、越有重量感")]
    public float spinUpTime = 2.5f;
    [Tooltip("滑行時間常數（秒）：關機後靠慣性慢慢停")]
    public float coastTime = 4f;
    public ParticleSystem splash;

    [Header("發電機本體")]
    public Transform body;                    // 要震動的機身（不填 = 本物件）
    public float shakeAmount = 0.004f;        // 震幅（公尺）
    public Transform rotor;                   // 發電機風扇 / 皮帶輪（可選）
    public Vector3 rotorAxis = Vector3.forward;
    public float rotorMaxRpm = 1800f;

    [Header("指示燈（自發光）")]
    public Renderer[] indicatorLights;
    public Color offColor = new Color(0.35f, 0.02f, 0.02f);
    public Color crankColor = new Color(1f, 0.6f, 0.05f);
    public Color runColor = new Color(0.1f, 1f, 0.3f);
    public float emissionIntensity = 3f;
    public Light statusLight;                 // 可選：一盞小點光源，讓周圍也被照亮

    [Header("排氣煙")]
    public Transform exhaustPoint;
    public ParticleSystem exhaust;            // 不填且有 exhaustPoint 會自動產生

    [Header("電纜與電流")]
    public Transform cableStart;
    public Transform cableEnd;
    public float cableSag = 0.1f;             // 電纜下垂量（公尺）
    public float cableWidth = 0.035f;
    public int pulseCount = 4;
    public Color pulseColor = new Color(0.3f, 0.9f, 1f);

    [Header("聲音（不給音檔就用合成音）")]
    public AudioClip engineClip;              // 引擎循環音（可選）
    public AudioClip startClip;               // 啟動聲（可選）
    [Range(0f, 1f)] public float volume = 0.5f;

    [Header("電氣數值（儀表顯示用）")]
    public float ratedVoltage = 220f;
    public float ratedPowerKW = 0.75f;        // 1 馬力水車約 0.75 kW
    public bool showMeter = true;

    // ---- 狀態 ----
    public State state { get; private set; } = State.Off;
    public float powerNorm { get; private set; }     // 0~1 輸出功率
    public float wheelRpm { get; private set; }
    public float voltage { get; private set; }
    public float current { get; private set; }
    public float powerKW => voltage * current / 1000f;
    public double energyKWh { get; private set; }    // 本次 Play 累計耗電

    Vector3 bodyBasePos; Quaternion bodyBaseRot;
    LineRenderer cable;
    readonly List<Transform> pulses = new List<Transform>();
    readonly List<Material> pulseMats = new List<Material>();
    readonly List<Material> lightMats = new List<Material>();
    AudioSource engineSrc, oneShotSrc;
    float target;                 // 目標功率 0~1
    float cough;                  // 點火咳嗽的瞬間衝擊
    float pulsePhase;

    // 合成音（音訊執行緒用，不能呼叫 Unity API）
    volatile float synthFreq = 40f, synthGain = 0f;
    double synthPhase; System.Random rng = new System.Random();
    int sampleRate;

    // 新增欄位
    volatile bool engineClipPresent;

    void Start()
    {
        Application.runInBackground = true;   // 切到儀表板（Unity 失焦）時場景仍持續運轉
        if (body == null) body = transform;
        bodyBasePos = body.localPosition; bodyBaseRot = body.localRotation;
        sampleRate = AudioSettings.outputSampleRate;

        foreach (var r in indicatorLights)
            if (r != null) { var m = r.material; m.EnableKeyword("_EMISSION"); lightMats.Add(m); }

        SetupAudio();
        SetupExhaust();
        SetupCable();
        if (startOnPlay) StartGenerator();
    }

    // 給 UI 按鈕呼叫
    Coroutine startRoutine;
    public void StartGenerator()
    {
        if ((state == State.Off || state == State.Stopping) && startRoutine == null)
            startRoutine = StartCoroutine(StartUp());
    }
    // 調整運轉負載（0.2~1），例如水質連動：常態 0.6、溶氧不足 1.0
    public void SetLoad(float level) { runLevel = Mathf.Clamp(level, 0.2f, 1f); }
    public void StopGenerator()
    {
        if (state != State.Running && state != State.Cranking) return;
        if (startRoutine != null) { StopCoroutine(startRoutine); startRoutine = null; }   // 點火中也能取消
        state = State.Stopping;
    }

    // ================================================================ 控制
    void Update()
    {
        if (Input.GetKeyDown(toggleKey))
        {
            if (state == State.Off || state == State.Stopping) StartGenerator();
            else StopGenerator();
        }

        float dt = Time.deltaTime;
        if (state == State.Stopping || state == State.Off) target = 0f;
        else if (state == State.Running) target = runLevel;                   // 運轉中依負載平順加減速

        // 功率與轉速：一階慣性（起步慢、停止靠滑行）
        float tau = target > powerNorm ? spinUpTime : coastTime;
        powerNorm = Mathf.Lerp(powerNorm, target, 1f - Mathf.Exp(-dt / Mathf.Max(0.05f, tau)));
        if (state == State.Stopping && powerNorm < 0.01f) { powerNorm = 0f; state = State.Off; }
        cough = Mathf.MoveTowards(cough, 0f, dt * 4f);

        wheelRpm = powerNorm * wheelMaxRpm;
        if (wheel) wheel.Rotate(wheelAxis, wheelRpm * 6f * dt, Space.Self);       // RPM × 6 = 度/秒
        if (rotor) rotor.Rotate(rotorAxis, powerNorm * rotorMaxRpm * 6f * dt, Space.Self);

        UpdateElectrical();
        energyKWh += powerKW * dt / 3600.0;                                       // kW × 小時 = kWh
        UpdateShake();
        UpdateLights();
        UpdateParticles();
        UpdateCable(dt);
        UpdateAudio();
    }

    IEnumerator StartUp()
    {
        state = State.Cranking;
        if (startClip) oneShotSrc.PlayOneShot(startClip, volume);
        // 點火：咳兩下才發動
        for (int i = 0; i < 2; i++)
        {
            cough = 1f; target = 0.12f;
            yield return new WaitForSeconds(0.35f);
            target = 0.02f;
            yield return new WaitForSeconds(0.25f);
        }
        cough = 1f;
        state = State.Running;
        target = runLevel;
        startRoutine = null;
    }

    // ================================================================ 電氣
    void UpdateElectrical()
    {
        // 電壓：轉速夠才建立，運轉中有 ±0.5% 微擾動（像真的電表）
        float n = Mathf.PerlinNoise(Time.time * 1.7f, 0.3f) - 0.5f;
        float vBuild = Mathf.SmoothStep(0f, 1f, Mathf.InverseLerp(0.15f, 0.6f, powerNorm));
        voltage = ratedVoltage * vBuild * (1f + n * 0.01f);
        // 電流跟負載走（額定電流 = 額定功率 ÷ 額定電壓）；功率 = 電壓 × 電流 → 電壓沒建立前幾乎不耗電
        float ratedA = ratedPowerKW * 1000f / Mathf.Max(1f, ratedVoltage);
        current = voltage > 1f ? ratedA * powerNorm * (0.92f + 0.08f * Mathf.PerlinNoise(Time.time * 0.6f, 4f)) : 0f;
    }

    // ================================================================ 震動
    void UpdateShake()
    {
        float amp = shakeAmount * (powerNorm * 0.6f + cough * 3f + (state == State.Cranking ? 0.4f : 0f));
        float f = 18f + powerNorm * 30f;                     // 轉越快震動越細碎
        float t = Time.time * f;
        Vector3 off = new Vector3(Mathf.PerlinNoise(t, 0f) - 0.5f, Mathf.PerlinNoise(0f, t) - 0.5f,
                                  Mathf.PerlinNoise(t, t) - 0.5f) * 2f * amp;
        body.localPosition = bodyBasePos + off;
        body.localRotation = bodyBaseRot * Quaternion.Euler(off.z * 120f, 0f, off.x * 120f);
    }

    // ================================================================ 指示燈
    void UpdateLights()
    {
        Color c; float k = emissionIntensity;
        switch (state)
        {
            case State.Running: c = runColor; k *= 0.85f + 0.15f * Mathf.PerlinNoise(Time.time * 8f, 1f); break;
            case State.Cranking: c = crankColor; k *= Mathf.PingPong(Time.time * 6f, 1f) > 0.5f ? 1f : 0.15f; break;
            case State.Stopping: c = Color.Lerp(offColor, runColor, powerNorm); break;
            default: c = offColor; k = 0.6f; break;
        }
        foreach (var m in lightMats) m.SetColor("_EmissionColor", c * k);
        if (statusLight) { statusLight.color = c; statusLight.intensity = k * 0.4f; }
    }

    // ================================================================ 粒子
    void SetupExhaust()
    {
        if (exhaust != null || exhaustPoint == null) return;
        var go = new GameObject("ExhaustSmoke");
        go.transform.SetParent(exhaustPoint, false);
        exhaust = go.AddComponent<ParticleSystem>();
        var main = exhaust.main;
        main.startLifetime = 1.6f; main.startSpeed = 0.6f; main.startSize = new ParticleSystem.MinMaxCurve(0.08f, 0.22f);
        main.startColor = new Color(0.35f, 0.35f, 0.35f, 0.35f); main.gravityModifier = -0.05f;
        main.simulationSpace = ParticleSystemSimulationSpace.World;
        var shape = exhaust.shape; shape.shapeType = ParticleSystemShapeType.Cone; shape.angle = 12f; shape.radius = 0.02f;
        var sizeOverLife = exhaust.sizeOverLifetime; sizeOverLife.enabled = true;
        sizeOverLife.size = new ParticleSystem.MinMaxCurve(1f, AnimationCurve.Linear(0, 0.6f, 1, 2.5f));
        var col = exhaust.colorOverLifetime; col.enabled = true;
        var g = new Gradient();
        g.SetKeys(new[] { new GradientColorKey(Color.gray, 0), new GradientColorKey(Color.white, 1) },
                  new[] { new GradientAlphaKey(0.4f, 0), new GradientAlphaKey(0f, 1) });
        col.color = g;
        var rend = go.GetComponent<ParticleSystemRenderer>();
        Shader ps = Shader.Find("Universal Render Pipeline/Particles/Unlit") ?? Shader.Find("Particles/Standard Unlit")
                    ?? Shader.Find("Sprites/Default");                                   // URP / 內建管線都能用
        rend.material = new Material(ps);
    }

    void UpdateParticles()
    {
        if (exhaust)
        {
            var em = exhaust.emission;
            em.rateOverTime = 4f + powerNorm * 18f + cough * 60f;
            if (state == State.Off && powerNorm <= 0f) { if (exhaust.isEmitting) exhaust.Stop(); }
            else if (!exhaust.isEmitting) exhaust.Play();
        }
        if (splash)
        {
            var em = splash.emission;
            em.rateOverTime = powerNorm * powerNorm * 120f;     // 轉速平方：慢轉幾乎沒水花
            if (powerNorm > 0.05f && !splash.isEmitting) splash.Play();
        }
    }

    // ================================================================ 電纜與電流
    void SetupCable()
    {
        if (cableStart == null || cableEnd == null) return;
        var go = new GameObject("PowerCable");
        go.transform.SetParent(transform, false);
        cable = go.AddComponent<LineRenderer>();
        cable.positionCount = 24; cable.widthMultiplier = cableWidth; cable.useWorldSpace = true;
        cable.material = new Material(Shader.Find("Sprites/Default"));
        cable.startColor = cable.endColor = new Color(0.08f, 0.08f, 0.09f);

        Shader lit = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard");
        for (int i = 0; i < pulseCount; i++)
        {
            var p = GameObject.CreatePrimitive(PrimitiveType.Sphere);
            Destroy(p.GetComponent<Collider>());
            p.name = "EnergyPulse"; p.transform.SetParent(go.transform, false);
            p.transform.localScale = Vector3.one * cableWidth * 2.2f;
            var m = new Material(lit); m.EnableKeyword("_EMISSION");
            m.color = pulseColor; p.GetComponent<Renderer>().material = m;
            pulses.Add(p.transform); pulseMats.Add(m);
        }
    }

    Vector3 CablePoint(float t)
    {
        Vector3 a = cableStart.position, b = cableEnd.position;
        Vector3 mid = (a + b) * 0.5f + Vector3.down * cableSag;            // 下垂的二次貝茲曲線
        return (1 - t) * (1 - t) * a + 2 * (1 - t) * t * mid + t * t * b;
    }

    void UpdateCable(float dt)
    {
        if (cable == null) return;
        for (int i = 0; i < cable.positionCount; i++) cable.SetPosition(i, CablePoint(i / (cable.positionCount - 1f)));

        float live = Mathf.InverseLerp(0.15f, 0.6f, powerNorm);          // 有電壓才看得到電流
        pulsePhase += dt * (0.25f + 1.2f * powerNorm);                     // 電越強流越快
        for (int i = 0; i < pulses.Count; i++)
        {
            float t = Mathf.Repeat(pulsePhase + i / (float)pulses.Count, 1f);
            pulses[i].position = CablePoint(t);
            float glow = live * (0.6f + 0.4f * Mathf.Sin((t + Time.time) * 20f + i));
            pulses[i].gameObject.SetActive(live > 0.02f);
            pulseMats[i].SetColor("_EmissionColor", pulseColor * glow * 4f);
        }
        // 電纜本身也微微帶電發亮
        Color baseC = new Color(0.08f, 0.08f, 0.09f);
        cable.startColor = cable.endColor = Color.Lerp(baseC, pulseColor * 0.35f, live * 0.35f);
    }

    // ================================================================ 聲音
    void SetupAudio()
    {
        engineSrc = gameObject.AddComponent<AudioSource>();
        engineSrc.loop = true; engineSrc.spatialBlend = 1f; engineSrc.minDistance = 2f; engineSrc.maxDistance = 30f;
        engineSrc.playOnAwake = false;
        if (engineClip) { engineSrc.clip = engineClip; engineSrc.volume = 0f; }
        engineClipPresent = engineClip != null;   // 在主線程做一次判斷
        engineSrc.Play();                                                   // 沒有 clip 時由 OnAudioFilterRead 合成
        oneShotSrc = gameObject.AddComponent<AudioSource>();
        oneShotSrc.spatialBlend = 1f; oneShotSrc.playOnAwake = false;
    }

    void UpdateAudio()
    {
        float load = Mathf.Clamp01(powerNorm + cough * 0.5f);
        if (engineClip)
        {
            engineSrc.pitch = 0.6f + 0.6f * powerNorm + cough * 0.2f;
            engineSrc.volume = volume * Mathf.Clamp01(load * 1.2f);
        }
        else
        {
            synthFreq = 28f + 52f * powerNorm + cough * 15f;               // 基頻 28→80 Hz
            synthGain = volume * 0.25f * Mathf.Clamp01(load * 1.3f);
        }
    }

    // 合成引擎聲：基頻 + 2、3 次諧波 + 少量雜音（模擬燃燒與機械聲）
    void OnAudioFilterRead(float[] data, int channels)
    {
        if (engineClipPresent) return;
        float f = synthFreq, g = synthGain;
        double inc = 2.0 * Mathf.PI * f / Mathf.Max(1, sampleRate);
        for (int i = 0; i < data.Length; i += channels)
        {
            synthPhase += inc;
            if (synthPhase > 2.0 * Mathf.PI * 1000) synthPhase -= 2.0 * Mathf.PI * 1000;
            float s = (float)(System.Math.Sin(synthPhase) * 0.6 + System.Math.Sin(synthPhase * 2) * 0.3
                              + System.Math.Sin(synthPhase * 3) * 0.15);
            s = s * (0.85f + 0.15f * (float)System.Math.Sin(synthPhase * 0.5)) + (float)(rng.NextDouble() - 0.5) * 0.25f;
            s *= g;
            for (int c = 0; c < channels; c++) data[i + c] += s;
        }
    }

    // ================================================================ 儀表
    void OnGUI()
    {
        if (!showMeter) return;
        GUI.Box(new Rect(10, 10, 240, 132), "");
        string st = state == State.Running ? "<color=#33ff66>RUNNING</color>" :
                    state == State.Cranking ? "<color=#ffaa22>STARTING</color>" :
                    state == State.Stopping ? "<color=#ffcc66>STOPPING</color>" : "<color=#ff5555>OFF</color>";
        var s = new GUIStyle(GUI.skin.label) { richText = true, fontSize = 14 };
        GUI.Label(new Rect(18, 14, 230, 22), $"<b>GENERATOR</b>  {st}", s);
        GUI.Label(new Rect(18, 36, 230, 22), $"Voltage  {voltage,6:F1} V", s);
        GUI.Label(new Rect(18, 56, 230, 22), $"Current  {current,6:F2} A", s);
        GUI.Label(new Rect(18, 76, 230, 22), $"Power    {voltage * current / 1000f,6:F2} kW", s);
        GUI.Label(new Rect(18, 96, 230, 22), $"Aerator  {wheelRpm,6:F0} RPM   [{toggleKey}]", s);
        GUI.Label(new Rect(18, 116, 230, 22), $"Energy   {energyKWh,6:F4} kWh", s);
    }

    void OnDestroy()
    {
        foreach (var m in lightMats) if (m) Destroy(m);
        foreach (var m in pulseMats) if (m) Destroy(m);
    }
}