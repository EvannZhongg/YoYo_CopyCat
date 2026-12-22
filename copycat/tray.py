"""Desktop controls. The native event loop owns the main thread."""
import logging
from threading import Thread
import webbrowser

from copycat import runtime


def create(url, quit_app, check_updates):
    try:
        from PIL import Image
        from pystray import Icon, Menu, MenuItem
    except (ImportError, OSError):
        logging.warning("System tray unavailable, use the workbench or CLI to quit")
        return None

    def label(zh, en):
        return en if runtime.read("preferences.json").get("language") == "en" else zh

    def check(icon):
        def notify():
            try:
                update = check_updates()
            except ValueError:
                message = label("检查失败，请检查网络连接", "Could not check for updates")
            else:
                if update:
                    message = label("可在工作台安装更新", "Update available in the workbench")
                    webbrowser.open(url)
                else:
                    message = label("已是最新版本", "You're up to date")
            if icon.visible and icon.HAS_NOTIFICATION:
                icon.notify(message, icon.title)
        Thread(target=notify, daemon=True).start()

    menu = Menu(
        MenuItem(lambda _: label("打开工作台", "Open workbench"), lambda: webbrowser.open(url), default=True),
        MenuItem(lambda _: label("检查更新", "Check for updates"), check, visible=runtime.FROZEN),
        Menu.SEPARATOR,
        MenuItem(lambda _: label("退出", "Quit"), quit_app),
    )
    with Image.open(runtime.ROOT / "web/logo.png") as image:
        image.thumbnail((128, 128), Image.Resampling.LANCZOS)
        return Icon("YoYo CopyCat", image.convert("RGBA"), f"YoYo CopyCat {runtime.VERSION}", menu)


def run(icon, serve, quit_app):
    if icon is None:
        return serve()

    def worker():
        try:
            serve()
        finally:
            icon.stop()

    service = Thread(target=worker)

    def ready(icon):
        try:
            icon.visible = True
        finally:
            service.start()

    try:
        icon.run(setup=ready)
    finally:
        quit_app()
        if service.ident is not None:
            service.join()
