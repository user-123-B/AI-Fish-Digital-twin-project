// ===========================================================================
// 檔案 File：Wheel.cs
// 中文：增氧機水車輪旋轉
// English: Aerator paddle-wheel rotation
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using System.Collections;
using System.Collections.Generic;
using UnityEngine;

public class Wheel : MonoBehaviour
{
    [Header("旋轉速度")]
    public float rotationSpeed = 720f; // 每秒旋轉的角度，可以在 Unity 面板中調整

    // Start is called before the first frame update
    void Start()
    {

    }

    // Update is called once per frame
    void Update()
    {
        // 參數分別是 (X軸, Y軸, Z軸)，現在我們將速度放在 X 軸上
        // 乘上 Time.deltaTime 可以確保轉動速度平滑，不會受到電腦幀率 (FPS) 高低的影響
        transform.Rotate(0f,0f, rotationSpeed * Time.deltaTime);
    }
}
