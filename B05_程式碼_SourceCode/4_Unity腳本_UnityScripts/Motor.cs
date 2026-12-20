// ===========================================================================
// 檔案 File：Motor.cs
// 中文：增氧機馬達旋轉與引擎聲
// English: Aerator motor rotation and engine sound
// 執行／位置 Usage：Unity 專案 Assets/Script
// ===========================================================================
using System.Collections;
using System.Collections.Generic;
using UnityEngine;

public class Motor : MonoBehaviour
{
    [Header("旋轉速度")]
    public float rotationSpeed = 360f; // 每秒旋轉的角度，可以在 Unity 面板中調整
    public AudioSource engineSound; // 拖曳 AudioSource 元件到此處
    public float speed = 0f; // 新增 speed 變數，預設為 0，可在 Inspector 調整

    // Start is called before the first frame update
    void Start()
    {
        
    }

    // Update is called once per frame
    void Update()
    {
        // 1. 執行旋轉
        transform.Rotate(0f, -rotationSpeed * Time.deltaTime, 0f);

        // 2. 將 rotationSpeed 的值賦予給 speed，讓音效邏輯能偵測到
        speed = rotationSpeed;

        // 3. 音效邏輯
        if (speed > 0.1f)
        {
            if (engineSound != null) // 多加一個檢查，避免沒拉元件導致當機
            {
                if (!engineSound.isPlaying) engineSound.Play();
                engineSound.pitch = 0.5f + (speed * 0.001f); // 這裡調整為 0.001，因為 rotationSpeed 是 360，乘 0.1 會變太大
            }
        }
        else
        {
            if (engineSound != null) engineSound.Stop();
        }
    }
}
