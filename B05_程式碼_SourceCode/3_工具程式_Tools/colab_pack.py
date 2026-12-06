# =============================================================================
# 檔案：colab_pack.py
# 中文：把資料集打包成 Colab 用的 zip（壓縮檔內的資料夾名稱維持 RoboflowFish／YoloDataset，
#       與 10_train_yolo_colab.ipynb 筆記本相同，筆記本不用改）
# English: Pack the local datasets into zip files for Google Colab training. Inside the zip the
#          top folder keeps the original names (RoboflowFish / YoloDataset) expected by the notebook.
# 用法 Usage：由「Colab打包上傳_PackForColab.bat」呼叫，也可單獨執行 python 3_工具程式_Tools/colab_pack.py
# =============================================================================
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / '2_後端_Backend'))
import paths as P                                                # 專案共用路徑

OUT = Path(__file__).resolve().parent / 'colab_upload'           # 輸出資料夾：3_工具程式_Tools/colab_upload


def pack(src: Path, inner_name: str):
    """把 src 資料夾整個壓成 OUT/inner_name.zip，壓縮檔內頂層資料夾叫 inner_name"""
    if not src.exists():
        print(f'略過（找不到）：{src}')
        return
    OUT.mkdir(exist_ok=True)
    dst = OUT / f'{inner_name}.zip'
    n = 0
    with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in src.rglob('*'):
            if f.is_file() and '_split' not in f.parts:          # _split 是訓練時自動產生的切分，不必上傳
                z.write(f, Path(inner_name) / f.relative_to(src))
                n += 1
    print(f'完成：{dst.name}（{n} 個檔案）← {src.name}')


if __name__ == '__main__':
    pack(P.REAL_DATA, 'RoboflowFish')                            # 真實端：黑／紅吳郭魚真實照片（必傳）
    if (P.SIM_DATA / 'images').exists():
        pack(P.SIM_DATA, 'YoloDataset')                          # 虛擬端：Unity 合成影像（有才傳）
