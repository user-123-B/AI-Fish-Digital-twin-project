# ============================================================================
# 檔案 File：17_download_candidates.py
# 中文：下載候選真魚資料集：從 Roboflow Universe 下載水中吳郭魚候選資料集（需私人 API 金鑰）
# English: Downloads candidate underwater tilapia datasets from Roboflow Universe (requires a private API key)
# 執行／位置 Usage：真實端下載資料集_DownloadDataset.bat
# ============================================================================
"""
AI Fish - 下載「水中吳郭魚」候選資料集（Roboflow Universe）→ 6_資料集_Datasets/_candidates/<key>
之後由 18_build_real_dataset.py 挑圖、統一學名類別。
用法：python 3_工具程式_Tools/17_download_candidates.py   （自動讀 roboflow_key.txt）
"""
import sys, traceback
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "2_後端_Backend"))
import paths as P

OUT = P.DATASETS / '_candidates'
CANDIDATES = [
    # 小的先下載
    ('school-f86ev', 'separate-species-of-freshwater-fish-project-v.3'),
    ('nathan-fjkcg', 'final-y8hqm'),
    ('tilapia-monitoring', 'tilapia-detection'),
    ('warmwater', 'new_lot_images'),
    ('tilapia-52hng', 'tilapia-2-pjo6c'),
    ('agdas-workspace', 'tilapia-6cm'),
    ('agdas-workspace', 'tilapia-8-cm'),
    ('developer-ntkww', 'inlandfishdetection_measurement'),
    ('fyp-1zfva', 'red-tilapia-detection'),
    ('fyp-1zfva', 'top-red-tilapia-detection'),
    ('object-detection-o1ccy', 'tilapia-loo8j'),
    ('kenken-0waeu', 'tilapia-eu2b7'),
    ('augmentation-ogs0j', 'tilapia-detect'),
    ('adel-71hoc', 'red-tilapia'),
    ('tesis-3wn8r', 'tesis-ry0xn'),
    ('aquasentinel-te49o', 'v1-ltthc'),
    ('fish-zrrd3', 'fish-detection-zxsbs'),
    ('uniska-qdaay', 'detect-health-length-nile'),
    ('tilafresh', 'tilafresh'),
]


def main():
    from roboflow import Roboflow
    key = (P.ROOT / 'roboflow_key.txt').read_text(encoding='utf-8').strip()
    rf = Roboflow(api_key=key)
    only = set(sys.argv[1:])
    for ws, proj in CANDIDATES:
        if only and proj not in only:
            continue
        dst = OUT / f'{ws}__{proj}'
        if (dst / 'data.yaml').exists():
            print(f'[略過] {ws}/{proj} 已下載', flush=True); continue
        try:
            project = rf.workspace(ws).project(proj)
            vers = project.versions()
            if not vers:
                print(f'[無版本] {ws}/{proj}', flush=True); continue
            v = max(vers, key=lambda v: int(str(v.version).split('/')[-1]))
            print(f'[下載] {ws}/{proj} v{str(v.version).split("/")[-1]}', flush=True)
            v.download('yolov8', location=str(dst), overwrite=True)
            n = sum(1 for _ in dst.rglob('*.jpg'))
            print(f'   OK {n} jpg', flush=True)
        except Exception as e:
            print(f'[失敗] {ws}/{proj}: {e}', flush=True)
            traceback.print_exc()
    print('DONE', flush=True)


if __name__ == '__main__':
    main()
