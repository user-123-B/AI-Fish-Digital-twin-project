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