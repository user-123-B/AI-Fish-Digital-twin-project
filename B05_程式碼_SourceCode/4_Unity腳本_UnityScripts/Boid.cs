// ===========================================================================
// 檔案 File：Boid.cs
// 中文：單尾魚的群游行為（Boids：分離、對齊、內聚）；isBackground 標記背景魚
// English: Single-fish schooling behaviour (Boids: separation, alignment, cohesion); isBackground marks background fish
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using UnityEngine;
using System.Collections.Generic;

public class Boid : MonoBehaviour
{
    public BoidManager manager;
    public Vector3 velocity;
    public Vector3 acceleration;

    [Header("Boid Parameters")]
    public float maxSpeed = 3f;
    public float maxForce = 1.5f;
    public float perceptionRadius = 3f;
    public float avoidanceRadius = 1f;
    public float wanderStrength = 0.8f;

    [Header("立體游動 (垂直方向)")]
    [Tooltip("上下擺動振幅(米)，淺池(<3m)建議 0.5-0.8，深池(>3m)可拉到 1.2-1.8")]
    public float verticalAmplitude = 0.7f;
    [Tooltip("上下擺動頻率(Hz)，數值越小越緩")]
    public float verticalFrequency = 0.25f;
    [Tooltip("垂直跟隨目標 Y 的彈性 (越大越快趨近)")]
    public float verticalResponseStrength = 1.5f;

    [Header("身體擺動 (尾巴效果)")]
    [Tooltip("身體左右擺動最大角度(度)")]
    public float bodySwayAngle = 10f;
    [Tooltip("身體擺動頻率(Hz)，越高擺越快")]
    public float bodySwayFrequency = 4.5f;
    [Tooltip("身體擺動是否依速度縮放 (慢游時擺小、快游時擺大)")]
    public bool swayScaleWithSpeed = true;

    private Vector3 wanderDirection;
    private float verticalPhase;   // 每隻魚的垂直相位
    private float swayPhase;       // 每隻魚的擺動相位
    private readonly List<Boid> cachedNeighbors = new List<Boid>();   // 重複使用的鄰居清單（每幀不再 new，避免 GC 造成畫面頓一下）
    // 魚種：由 BoidManager 在生成時指派（"black" / "red"）
    public string speciesType = "red";
    // 背景魚：批次實驗時留在畫面上的其他魚，照常游動、照常被 YOLO 偵測與顯示，但不列入這一批的真值與統計
    [HideInInspector] public bool isBackground;

    void Start()
    {
        if (manager == null)
            manager = FindObjectOfType<BoidManager>();

        Vector3 dir = new Vector3(
            Random.Range(-1f, 1f),
            0f,
            Random.Range(-1f, 1f)
        ).normalized;

        velocity = dir * maxSpeed;
        wanderDirection = dir;

        // 每隻魚的初始相位隨機，避免所有魚同步擺動
        verticalPhase = Random.Range(0f, Mathf.PI * 2f);
        swayPhase = Random.Range(0f, Mathf.PI * 2f);
    }

    void Update()
    {
        if (manager == null) return;
        manager.GetNeighbors(this, perceptionRadius, cachedNeighbors);   // 每幀只找一次鄰居（舊版找兩次）
        Flock();
        UpdatePosition();
        // 體型估測主題：魚只負責游動；體型量測由 11_SizeEstimator 獨立進行，
        // 不再從這裡送行為遙測（已移除，聚焦體型主題）。
    }

    void Flock()
    {
        acceleration = Vector3.zero;

        List<Boid> neighbors = cachedNeighbors;

        Vector3 separation = Separate(neighbors) * manager.separationWeight;
        Vector3 alignment = Align(neighbors) * manager.alignmentWeight;
        Vector3 cohesion = Cohese(neighbors) * manager.cohesionWeight;
        Vector3 avoid = AvoidObstacles() * manager.obstacleAvoidanceWeight;
        Vector3 bounds = StayInBounds() * manager.boundsWeight;
        Vector3 wander = Wander() * manager.wanderWeight;

        acceleration += separation + alignment + cohesion + avoid + bounds + wander;
        acceleration = Vector3.ClampMagnitude(acceleration, maxForce);
    }

    void UpdatePosition()
    {
        // 速度由加速度累加 (不再強制 y=0，允許垂直分量)
        velocity += acceleration * Time.deltaTime;

        // === 垂直目標 Y：池中央高度 + 正弦波擺動，每隻魚相位不同 ===
        float midY = (manager.boundsMin.y + manager.boundsMax.y) * 0.5f;
        float targetY = midY + Mathf.Sin(
            Time.time * verticalFrequency * Mathf.PI * 2f + verticalPhase
        ) * verticalAmplitude;
        // 防止超出池邊界
        targetY = Mathf.Clamp(targetY,
            manager.boundsMin.y + 0.3f,
            manager.boundsMax.y - 0.3f);
        // 緩慢趨近目標 Y
        velocity.y = (targetY - transform.position.y) * verticalResponseStrength;

        // 速度上限
        velocity = Vector3.ClampMagnitude(velocity, maxSpeed);

        // 位置更新
        transform.position += velocity * Time.deltaTime;

        // === 朝向 + 身體擺動 ===
        if (velocity.magnitude > 0.01f)
        {
            // 基本朝向：朝速度方向 (允許 Y 分量，魚頭可微微上下傾斜)
            Vector3 forward = velocity.normalized;
            Quaternion targetRot = Quaternion.LookRotation(-forward);

            // 身體擺動 (尾巴效果)：Y 軸正弦波，每隻魚相位不同
            float speedFactor = swayScaleWithSpeed
                ? Mathf.Clamp01(velocity.magnitude / maxSpeed)
                : 1f;
            float swayDeg = Mathf.Sin(
                Time.time * bodySwayFrequency * Mathf.PI * 2f + swayPhase
            ) * bodySwayAngle * speedFactor;
            Quaternion swayRot = Quaternion.Euler(0f, swayDeg, 0f);

            transform.rotation = Quaternion.Slerp(
                transform.rotation, targetRot * swayRot, Time.deltaTime * 4f
            );
        }

        // === 邊界硬裁切 (保險) ===
        Vector3 p = transform.position;
        p.x = Mathf.Clamp(p.x, manager.boundsMin.x, manager.boundsMax.x);
        p.y = Mathf.Clamp(p.y, manager.boundsMin.y, manager.boundsMax.y);
        p.z = Mathf.Clamp(p.z, manager.boundsMin.z, manager.boundsMax.z);
        transform.position = p;
    }

    Vector3 Separate(List<Boid> neighbors)
    {
        Vector3 steer = Vector3.zero;
        int count = 0;

        foreach (var other in neighbors)
        {
            float d = Vector3.Distance(transform.position, other.transform.position);
            if (d > 0 && d < avoidanceRadius)
            {
                Vector3 diff = (transform.position - other.transform.position).normalized;
                diff /= d;
                steer += diff;
                count++;
            }
        }

        if (count > 0)
        {
            steer /= count;
            return Steer(steer);
        }

        return Vector3.zero;
    }

    Vector3 Align(List<Boid> neighbors)
    {
        Vector3 sum = Vector3.zero;
        int count = 0;

        foreach (var other in neighbors)
        {
            float d = Vector3.Distance(transform.position, other.transform.position);
            if (d > 0 && d < perceptionRadius)
            {
                sum += other.velocity;
                count++;
            }
        }

        if (count > 0)
        {
            sum /= count;
            sum.y = 0f;
            Vector3 desired = sum.normalized * maxSpeed;
            Vector3 steer = desired - velocity;
            return Vector3.ClampMagnitude(steer, maxForce);
        }

        return Vector3.zero;
    }

    Vector3 Cohese(List<Boid> neighbors)
    {
        Vector3 center = Vector3.zero;
        int count = 0;

        foreach (var other in neighbors)
        {
            float d = Vector3.Distance(transform.position, other.transform.position);
            if (d > 0 && d < perceptionRadius)
            {
                center += other.transform.position;
                count++;
            }
        }

        if (count > 0)
        {
            center /= count;
            Vector3 dir = center - transform.position;
            return Steer(dir);
        }

        return Vector3.zero;
    }

    Vector3 AvoidObstacles()
    {
        RaycastHit hit;
        if (Physics.Raycast(transform.position, transform.forward, out hit, avoidanceRadius * 1.5f))
        {
            Vector3 avoidDirection = Vector3.Reflect(transform.forward, hit.normal);
            avoidDirection.y = 0f;
            return avoidDirection.normalized * maxForce;
        }

        return Vector3.zero;
    }

    Vector3 StayInBounds()
    {
        Vector3 pos = transform.position;
        Vector3 steer = Vector3.zero;
        float margin = 1.5f;

        if (pos.x < manager.boundsMin.x + margin)
            steer.x = 1f;
        else if (pos.x > manager.boundsMax.x - margin)
            steer.x = -1f;

        if (pos.z < manager.boundsMin.z + margin)
            steer.z = 1f;
        else if (pos.z > manager.boundsMax.z - margin)
            steer.z = -1f;

        steer.y = 0f;

        if (steer != Vector3.zero)
            return Steer(steer);

        return Vector3.zero;
    }

    Vector3 Wander()
    {
        wanderDirection += new Vector3(
            Random.Range(-1f, 1f),
            0f,
            Random.Range(-1f, 1f)
        ) * 0.2f;

        wanderDirection.y = 0f;
        wanderDirection.Normalize();

        Vector3 target = transform.forward + wanderDirection * wanderStrength;
        return Steer(target);
    }

    Vector3 Steer(Vector3 target)
    {
        Vector3 desired = target.normalized * maxSpeed;
        Vector3 steer = desired - velocity;
        return Vector3.ClampMagnitude(steer, maxForce);
    }

    public void SetManager(BoidManager manager)
    {
        this.manager = manager;
    }
}