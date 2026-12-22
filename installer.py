"""Self-contained, user-local installer. Replace only managed program files."""
import argparse
from pathlib import Path
import stat
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def install(folder):
    folder = folder.expanduser().resolve()
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / ".copycat-install"
    if not marker.is_file() and any(folder.iterdir()):
        raise ValueError("请选择空目录或现有 YoYo CopyCat 安装目录。")
    with TemporaryDirectory(dir=folder, ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp)
        with ZipFile(Path(__file__).parent / "payload.zip") as archive:
            cli_name, = [entry for entry in archive.namelist() if "/" not in entry]
            cli = folder / cli_name
            managed = (cli, folder / "_internal")
            for info in archive.infolist():
                file = Path(archive.extract(info, stage))
                if info.external_attr >> 16 & stat.S_IXUSR:
                    file.chmod(0o755)
        backup = stage / "previous"
        backup.mkdir()
        moved = []
        try:
            for path in managed:
                if path.exists():
                    path.rename(backup / path.name)
            for path in reversed(managed):
                (stage / path.name).rename(path)
                moved.append(path)
            marker.touch()
        except OSError:
            for path in moved:
                path.rename(stage / path.name)
            for path in backup.iterdir():
                path.rename(folder / path.name)
            raise
    return cli


def wizard(suggest):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    root = tk.Tk()
    root.title("YoYo CopyCat")
    panel = ttk.Frame(root, padding=24)
    panel.pack(fill="both", expand=True)
    dest = tk.StringVar(value=str(suggest))

    def choose():
        path = filedialog.askdirectory(initialdir=Path(dest.get()).parent)
        if path:
            folder = Path(path)
            if any(folder.iterdir()) and not (folder / ".copycat-install").exists():
                folder /= "YoYo CopyCat"
            dest.set(str(folder))

    def finish():
        if not dest.get().strip():
            return
        button.configure(state="disabled", text="正在安装…")
        root.update_idletasks()
        try:
            cli = install(Path(dest.get()))
        except Exception as error:
            messagebox.showerror("安装失败", f"请关闭运行中的程序，检查目录写入权限。\n{error}")
            button.configure(state="normal", text="安装")
            return
        if messagebox.askyesno("安装完成", f"已安装到 {cli.parent}\n现在启动 YoYo CopyCat？"):
            subprocess.Popen([cli], cwd=cli.parent)
        root.destroy()

    ttk.Label(panel, text="安装 YoYo CopyCat", font=("TkDefaultFont", 16, "bold")).grid(sticky="w")
    ttk.Label(panel, text="请选择个人可写目录。工作台数据、配置和工作区将保存在此处。").grid(sticky="w", pady=12)
    ttk.Entry(panel, textvariable=dest, width=58).grid(row=2, column=0, sticky="ew")
    ttk.Button(panel, text="浏览…", command=choose).grid(row=2, column=1, padx=6)
    button = ttk.Button(panel, text="安装", command=finish)
    button.grid(row=3, column=1, pady=(20, 0))
    root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--suggest", type=Path, default=Path.home() / "YoYo CopyCat")
    parser.add_argument("--directory", type=Path)
    import sys
    args = parser.parse_args(["--suggest=" + a[5:] if a.startswith("/DIR=") else a for a in sys.argv[1:]])
    if args.directory:
        install(args.directory)
    else:
        wizard(args.suggest)
