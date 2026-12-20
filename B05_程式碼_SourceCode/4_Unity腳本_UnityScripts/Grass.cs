// ===========================================================================
// 檔案 File：Grass.cs
// 中文：水草隨水流擺動的效果
// English: Sway animation for underwater grass
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using System.Collections;
using System.Collections.Generic;
using UnityEngine;

public class Grass : MonoBehaviour
{
    [Header("海草擺動設定")]
    public float swaySpeed = 2f;   // 水流擺動的速度
    public float swayAmount = 5f;   // 擺動的幅度（角度）

    private Quaternion startRotation;

    // Start is called before the first frame update
    void Start()
    {
        // 紀錄初始的旋轉角度，作為擺動的中心基準點
        startRotation = transform.localRotation;
    }

    // Update is called once per frame
    void Update()
    {
        // 利用 Mathf.Sin 和時間產生平滑的來回擺動數值
        float angle = Mathf.Sin(Time.time * swaySpeed) * swayAmount;

        // 將擺動角度加到初始旋轉上（這裡預設以 Z 軸擺動，若模型方向不同可改為 X 軸：Quaternion.Euler(angle, 0, 0)）
        transform.localRotation = startRotation * Quaternion.Euler(angle, 0, 0);
    }
}
