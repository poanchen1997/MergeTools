import os
import shutil, gzip
import re
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import glob
import subprocess
import sys
from pathlib import Path

BUFFER = 1024 * 1024  # 1MB chunk for streaming

def locate_bgzip(debug_print=None) -> str:
    """
    強化版：列出所有候選路徑並逐一測試，打印錯誤方便排查。
    搜尋順序：
      1) PyInstaller 臨時目錄下的 bin/bgzip.exe（若是打包版本）
      2) 與此檔同層的 bin/bgzip.exe
      3) 與此檔同層的 bgzip.exe
      4) 與此檔同層的 bin/bgzip（無副檔名）
      5) PATH 中的 bgzip（shutil.which）
      6) PATH 中的 bgzip.exe（shutil.which）
    """
    def log(s):
        if debug_print:
            debug_print(s)
        else:
            print(s)

    here = Path(__file__).resolve().parent
    candidates = []

    # 1) PyInstaller臨時目錄
    if hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "bin" / "bgzip.exe")

    # 2) 同層 bin/bgzip.exe
    candidates.append(here / "bin" / "bgzip.exe")
    # 3) 同層 bgzip.exe
    candidates.append(here / "bgzip.exe")
    # 4) 同層 bin/bgzip（無副檔名）
    candidates.append(here / "bin" / "bgzip")

    # 5) PATH: bgzip
    p = shutil.which("bgzip")
    if p: candidates.append(Path(p))
    # 6) PATH: bgzip.exe
    p = shutil.which("bgzip.exe")
    if p: candidates.append(Path(p))

    tried = []
    for c in candidates:
        c = Path(c)
        if not (str(c)):  # 防守
            continue
        tried.append(str(c))
        try:
            # 先檢查檔案存在
            if c.exists():
                # 試跑 -h；有些版本 -h 會回 1，所以只要能執行就算通過
                proc = subprocess.run([str(c), "-h"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                log(f"[bgzip 測試] {c} -> return={proc.returncode}")
                return str(c)
            else:
                log(f"[bgzip 未找到檔案] {c}")
        except Exception as e:
            log(f"[bgzip 執行失敗] {c} -> {e}")

    # 全部失敗
    msg = "找不到可用的 bgzip。\n已嘗試路徑：\n  " + "\n  ".join(tried) + \
          "\n\n請確認：\n1) 將 bgzip.exe 與所需 DLL 放在程式同層的 bin\\ 目錄\n2) 或把 bgzip 放入 PATH\n3) 若被封鎖，請解除封鎖"
    if debug_print:
        debug_print(msg)
    messagebox.showerror("錯誤", msg)
    sys.exit(2)

class FastqMergerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("FASTQ 合併工具（BGZF）")
        self.root.geometry("720x560")

        self.folder1 = tk.StringVar()
        self.folder2 = tk.StringVar()
        self.output_folder = tk.StringVar()
        self.threads = tk.IntVar(value=4)  # bgzip threads（0 表示不指定）
        self.samples = []

        self.bgzip_path = locate_bgzip()
        self.create_widgets()

    def create_widgets(self):
        frame = tk.Frame(self.root)
        frame.pack(pady=10, padx=10, fill="x")

        # Folder A
        tk.Label(frame, text="資料夾 A：").grid(row=0, column=0, sticky="w")
        tk.Entry(frame, textvariable=self.folder1, width=58).grid(row=0, column=1, padx=5)
        tk.Button(frame, text="選擇", command=lambda: self.browse_folder(self.folder1)).grid(row=0, column=2)

        # Folder B
        tk.Label(frame, text="資料夾 B：").grid(row=1, column=0, sticky="w")
        tk.Entry(frame, textvariable=self.folder2, width=58).grid(row=1, column=1, padx=5)
        tk.Button(frame, text="選擇", command=lambda: self.browse_folder(self.folder2)).grid(row=1, column=2)

        # Output folder
        tk.Label(frame, text="輸出資料夾：").grid(row=2, column=0, sticky="w")
        tk.Entry(frame, textvariable=self.output_folder, width=58).grid(row=2, column=1, padx=5)
        tk.Button(frame, text="選擇", command=lambda: self.browse_folder(self.output_folder)).grid(row=2, column=2)

        # Threads
        tk.Label(frame, text="bgzip 執行緒（-@）：").grid(row=3, column=0, sticky="w")
        tk.Spinbox(frame, from_=0, to=64, textvariable=self.threads, width=6).grid(row=3, column=1, sticky="w", padx=5)
        # 增加一個佔位按鈕，保持 layout 對齊
        tk.Label(frame, text="", width=8).grid(row=3, column=2)

        # Buttons
        tk.Button(frame, text="掃描樣本", command=self.scan_samples).grid(row=4, column=1, pady=10, sticky="e")
        tk.Button(frame, text="合併所選樣本（BGZF）", command=self.merge_selected).grid(row=4, column=2, pady=10)

        # Sample list
        self.sample_frame = tk.LabelFrame(self.root, text="可合併的樣本（同名樣本需同時存在於 A 與 B）")
        self.sample_frame.pack(fill="both", expand=True, padx=10, pady=10)

        self.sample_tree = ttk.Treeview(self.sample_frame, columns=("Sample"), show="headings", selectmode="extended")
        self.sample_tree.heading("Sample", text="樣本名稱")
        self.sample_tree.pack(fill="both", expand=True, padx=5, pady=5)

        # Log
        self.log = tk.Text(self.root, height=8)
        self.log.pack(fill="both", expand=False, padx=10, pady=(0,10))
        self.log.config(state="disabled")

    def log_print(self, msg: str):
        self.log.config(state="normal")
        self.log.insert("end", msg + "\n")
        self.log.see("end")
        self.log.config(state="disabled")
        self.root.update_idletasks()

    def browse_folder(self, var):
        folder = filedialog.askdirectory()
        if folder:
            var.set(folder)

    def scan_samples(self):
        folder1 = self.folder1.get().strip()
        folder2 = self.folder2.get().strip()
        if not folder1 or not folder2:
            messagebox.showerror("錯誤", "請選擇兩個資料夾")
            return

        def extract_sample_name(filename):
            # 支援 xxx_R1.fastq / xxx_R1.fastq.gz / xxx_R2.fastq / xxx_R2.fastq.gz
            m = re.match(r"([^_]+)_.*_R[12]\.fastq(?:\.gz)?$", filename, re.IGNORECASE)
            return m.group(1) if m else None

        samples1 = {extract_sample_name(f) for f in os.listdir(folder1) if extract_sample_name(f)}
        samples2 = {extract_sample_name(f) for f in os.listdir(folder2) if extract_sample_name(f)}
        self.samples = sorted(samples1 & samples2)

        for i in self.sample_tree.get_children():
            self.sample_tree.delete(i)
        for s in self.samples:
            self.sample_tree.insert("", "end", values=(s,))

        messagebox.showinfo("掃描完成", f"找到 {len(self.samples)} 個可合併樣本。")

    def _open_text_stream(self, fpath: str):
        """
        回傳開啟為『純文字 FASTQ 串流』的檔案物件：
        - 若副檔名為 .gz 用 gzip.open(..., 'rb')
        - 若是未壓縮 .fastq 用 open(..., 'rb')
        """
        fpath_lower = fpath.lower()
        if fpath_lower.endswith(".gz"):
            return gzip.open(fpath, "rb")
        else:
            return open(fpath, "rb")

    def _merge_pair_to_bgzf(self, files, out_file, threads: int = 0):
        """
        將 files（長度可>=2）以『解壓→串接→bgzip 重新壓縮』方式合併成 BGZF。
        """
        out_path = Path(out_file)
        out_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = [self.bgzip_path, "-c"]
        if threads and threads > 0:
            cmd.extend(["-@", str(threads)])

        self.log_print(f"執行：{' '.join(cmd)}  > {out_file}")

        with open(out_path, "wb") as w:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=w)
            try:
                for fp in files:
                    self.log_print(f"  讀取：{fp}")
                    with self._open_text_stream(fp) as fr:
                        shutil.copyfileobj(fr, proc.stdin, length=BUFFER)
            finally:
                if proc.stdin:
                    proc.stdin.close()

            rc = proc.wait()

        if rc != 0:
            # 失敗時刪除半成品
            try:
                if out_path.exists():
                    out_path.unlink()
            except Exception:
                pass
            raise RuntimeError(f"bgzip 失敗（return code={rc}）。")

    def merge_selected(self):
        folder1 = self.folder1.get().strip()
        folder2 = self.folder2.get().strip()
        outdir = self.output_folder.get().strip()
        threads = int(self.threads.get() or 0)

        if not outdir:
            messagebox.showerror("錯誤", "請選擇輸出資料夾")
            return
        os.makedirs(outdir, exist_ok=True)

        selected_items = self.sample_tree.selection()
        if not selected_items:
            messagebox.showerror("錯誤", "請選擇要合併的樣本")
            return

        # 合併前檢查 bgzip 是否可用
        try:
            _ = subprocess.run([self.bgzip_path, "-h"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except Exception:
            messagebox.showerror("錯誤", "執行 bgzip 失敗，請確認 bgzip.exe 可用。")
            return

        total_ok = 0
        for item in selected_items:
            sample = self.sample_tree.item(item)["values"][0]
            self.log_print(f"=== 處理樣本：{sample} ===")
            try:
                for r in ["R1", "R2"]:
                    # 支援 .fastq 與 .fastq.gz
                    pattern1_gz = os.path.join(folder1, f"{sample}_*{r}.fastq.gz")
                    pattern2_gz = os.path.join(folder2, f"{sample}_*{r}.fastq.gz")
                    pattern1_plain = os.path.join(folder1, f"{sample}_*{r}.fastq")
                    pattern2_plain = os.path.join(folder2, f"{sample}_*{r}.fastq")

                    files1 = glob.glob(pattern1_gz) or glob.glob(pattern1_plain)
                    files2 = glob.glob(pattern2_gz) or glob.glob(pattern2_plain)

                    if not files1 or not files2:
                        self.log_print(f"[Error] 找不到前綴為 {sample} 的 {r} 檔案")
                        continue

                    # 若同資料夾內有多個符合，按字典序取第一個（可自行改為更嚴格規則）
                    file1 = sorted(files1)[0]
                    file2 = sorted(files2)[0]

                    out_file = os.path.join(outdir, f"{sample}_{r}_merged.fastq.gz")
                    self.log_print(f"合併輸出：{out_file}")

                    # 這裡做的是『解壓→串接→bgzip』
                    self._merge_pair_to_bgzf([file1, file2], out_file, threads=threads)

                total_ok += 1
                self.log_print(f"[OK] {sample} 合併完成")
            except Exception as e:
                self.log_print(f"[FAILED] {sample} 合併失敗：{e}")

        messagebox.showinfo("完成", f"合併完成。成功：{total_ok} / 選取：{len(selected_items)}")

if __name__ == "__main__":
    root = tk.Tk()
    app = FastqMergerApp(root)
    root.mainloop()
