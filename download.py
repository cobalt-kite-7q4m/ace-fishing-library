"""Python 3.10+ and GitHub CLI. Run gh auth login first."""
import csv,hashlib,subprocess,sys
from pathlib import Path
root=Path(__file__).resolve().parent
dest=root/'downloads'
dest.mkdir(exist_ok=True)
options={'1':['atlas','fish','extras'],'2':['atlas','fish','extras','motion'],'3':['atlas','fish','extras','scenes'],'4':['evidence','extras'],'5':['bundles'],'6':[]}
key=sys.argv[1] if len(sys.argv)>1 else input('1 图鉴  2 三维游动  3 场景  4 实验记录  5 原始素材  6 全部\n请选择数字 > ').strip()
if key not in options:raise SystemExit('请输入 1 至 6')
def valid(p,size,h):
 if not p.exists() or p.stat().st_size!=int(size):return False
 digest=hashlib.sha256()
 with p.open('rb') as stream:
  for chunk in iter(lambda:stream.read(1048576),b''):digest.update(chunk)
 return digest.hexdigest()==h
failed=[]
with (root/'SHA256.csv').open(encoding='utf-8-sig',newline='') as table:
 rows=csv.reader(table);next(rows)
 for name,size,h in rows:
  if Path(name).name!=name or not name.endswith('.zip'):raise ValueError(name)
  if options[key] and name.split('.')[0].split('-')[0] not in options[key]:continue
  p=dest/name
  if valid(p,size,h):print('已校验',name);continue
  tmp=dest/(name+'.part')
  for attempt in range(3):
   print('下载',name,flush=True)
   ret=subprocess.run(['gh','release','download','archive-20261213','-R','cobalt-kite-7q4m/ace-fishing-library','-p',name,'-O',str(tmp),'--clobber'])
   if not ret.returncode and valid(tmp,size,h):
    tmp.replace(p);break
  else:failed.append(name)
if failed:raise SystemExit('请重新运行以补齐 '+', '.join(failed))
print('所选包全部通过 SHA-256 校验。请将 downloads 中需要的 ZIP 解压到同一目录。')
