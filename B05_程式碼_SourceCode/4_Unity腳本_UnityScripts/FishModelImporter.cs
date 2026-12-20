// ===========================================================================
// 檔案 File：FishModelImporter.cs
// 中文：匯入魚模型時自動開啟可讀取網格（量測頂點需要）
// English: Editor import hook that makes fish meshes readable (needed for vertex measurement)
// 執行／位置 Usage：Unity 專案 Assets/Script（Editor）
// ===========================================================================
using UnityEditor;

public class FishModelImporter : AssetPostprocessor
{
    void OnPreprocessModel()
    {
        // 依你的資料夾路徑調整
        if (assetPath.Contains("/Fish/") || assetPath.ToLower().Contains("fish"))
        {
            var mi = (ModelImporter)assetImporter;
            mi.isReadable = true;
        }
    }
}