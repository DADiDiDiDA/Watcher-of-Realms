# launch_via_launcher.py
# 通过沐瞳启动器启动《潮汐守望者》。
# 退出码: 0=成功  1=预处理失败  2=未捕获异常  3=启动器快捷方式无效
#         21=缺少依赖（与 run_pretask.cmd 的约定一致）
# 跨设备使用: 本目录的 moontonlauncher.lnk 必须指向【本机】的沐瞳启动器，
# 换设备后请自行创建快捷方式替换；按钮模板按 125% 缩放 + 简体中文界面截取。
# 关键改进：真正“等待更新完成”——点一次“更新”后持续轮询，直到“开始”重新出现再自动点击，
#           而不是固定等 10 秒。同时加强了启动器的拉起与前台保障。
import os
import glob
import re
import sys
import time
import shutil
import zipfile
import json
import datetime
import ctypes

try:
    import psutil
except ImportError:
    print("❌ 缺少依赖 psutil，请先执行: pip install psutil")
    raise SystemExit(21)
import atexit
import signal
import threading

# ---------- DPI 修复（必须在 import pyautogui 之前） ----------
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # 2 = PER_MONITOR_DPI_AWARE
    print("✅ 已设置 DPI awareness = 2")
except Exception as e:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        print("✅ 已设置 DPI awareness (user32 fallback)")
    except Exception as e2:
        print(f"⚠️ 设置 DPI awareness 失败: {e} / {e2}")

try:
    import pyautogui
except ImportError:
    print("❌ 缺少依赖 pyautogui(+Pillow)，请先执行: pip install pyautogui")
    raise SystemExit(21)
try:
    import pygetwindow as gw
except ImportError:
    print("❌ 缺少依赖 pygetwindow，请先执行: pip install pygetwindow")
    raise SystemExit(21)

# ---------- 路径与配置 ----------
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 运行时文件统一放 __pycache__（已被 .gitignore 忽略，不会进仓库）
LOG_DIR = os.path.join(SCRIPT_DIR, "__pycache__")
try:
    os.makedirs(LOG_DIR, exist_ok=True)
except Exception:
    LOG_DIR = SCRIPT_DIR  # 目录建不出来（权限等）就退回脚本根目录，日志不能没有地方写

LAUNCHER_LNK = os.path.join(SCRIPT_DIR, "moontonlauncher.lnk")
BUTTON_IMAGE = os.path.join(SCRIPT_DIR, "start_button.png")
UPDATE_BUTTON_IMAGE = os.path.join(SCRIPT_DIR, "update_button.png")
CONFIRM_BUTTON_IMAGE = os.path.join(SCRIPT_DIR, "confirm_button.png")

CONFIDENCE = 0.8
WINDOW_TITLE_KEYWORD = "Watcher Of Realms"
GAME_PROCESS_NAME = "Watcher of Realms.exe"
LAUNCHER_PROCESS_NAME = "moontonlauncher.exe"

# 历史遗留：旧版本的失败打包曾写到这里，仅保留在清理扫描里用于清掉遗留 zip，不再新写入
CACHE_DIR = r"D:\Automate\Cache"

# 日志文件（脚本自己的调试日志）
DEBUG_LOG = os.path.join(LOG_DIR, "pretask_debug.log")
RUN_LOG = os.path.join(LOG_DIR, "pretask_run.log")
RUN_PID_FILE = os.path.join(LOG_DIR, "pretask.pid")
STOP_FILE = os.path.join(LOG_DIR, "pretask.stop")
TAKEOVER_GRACE = 8                # 等待旧 pretask 优雅退出的秒数，超时才硬杀

# ---------- 时间参数（按需调整） ----------
LAUNCHER_WAIT_TIMEOUT = 90       # 拉起后等待启动器窗口出现的最长时间
LAUNCHER_STUCK_TIMEOUT = 60      # 等待界面期间，启动器连续多久没正常出现就判"卡死"
LAUNCHER_RELAUNCH_MAX = 3        # 一次运行里最多重拉启动器的次数，超过直接失败
READY_TIMEOUT = 45 * 60          # 等待“开始”可点（含更新下载 + 安装）的最长总时长
GAME_WAIT_TIMEOUT = 180          # 点击“开始”后等待游戏进程出现
POLL_INTERVAL = 3                # 主循环轮询间隔
UPDATE_RECLICK_COOLDOWN = 300    # 点击“更新”后的冷却：下载中界面可能仍显示“更新”，
                                 # 短冷却会反复打断下载，反而永远等不到“开始”
CONFIRM_RECLICK_COOLDOWN = 6     # 点击“确定”后的冷却，避免重复点击
PROGRESS_LOG_INTERVAL = 20       # 进度日志打印间隔

# 点击“开始”后的生效确认：启动器不在最前面时，第一次点击可能只起到“激活窗口”
# 的作用而不触发按钮；被别的窗口截走也是同样表现。所以点完要确认（游戏进程出现
# 或“开始”按钮从画面消失），没生效就重新置顶再点，而不是干等 180 秒才补点。
CLICK_VERIFY_ATTEMPTS = 3        # 单轮最多连点“开始”几次
CLICK_VERIFY_TIMEOUT = 12        # 每次点击后观察多久判定是否生效
CLICK_RETRY_INTERVAL = 4         # 判定未生效后，隔多久再点下一次
CLICK_VERIFY_OCR_INTERVAL = 2    # 点击后验证模板匹配的间隔

# 总时间预算：MFA 那边 pretask 没有超时，脚本一旦卡住连接任务就永远等不到。
# 这里给整次运行一个硬上限，到点主动失败并打包现场（正常成功只需约 20 秒，
# 大版本更新的下载期也算在预算内；预算比连接任务的多次重试窗口短，
# 留给 MFA 自己重试的机会比挂死 30 分钟更有价值）。
TOTAL_BUDGET = 25 * 60

# 日志与失败打包的保留天数，超过就清掉
LOG_RETENTION_DAYS = 7

# 进程启动时间（monotonic，不受系统对时影响），用于总预算判断
T_START = time.monotonic()

def log(msg):
    """统一日志：带时间戳写 stdout，并逐行追加到 pretask_run.log。
    日志由脚本自己写入文件，不由 cmd 重定向 stdout：
    否则残留进程会长期占用日志句柄，导致下一次 pretask 无法写日志直接失败。"""
    line = f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    try:
        with open(RUN_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _is_script_pid(pid, script_name):
    try:
        p = psutil.Process(pid)
        if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
            return False
        return script_name.lower() in " ".join(p.cmdline() or []).lower()
    except Exception:
        return False


def _stop_target_pid():
    """读取接管请求文件里记录的新 pretask pid（0 = 无请求）。"""
    try:
        with open(STOP_FILE, "r", encoding="utf-8") as f:
            return int((f.read() or "0").strip() or 0)
    except Exception:
        return 0


def start_stop_watcher():
    """后台监视线程：命中新一轮 pretask 的接管请求时优雅退出。

    terminate()/kill 属于硬杀，atexit / finally 都不会执行；因此接管方先写
    pretask.stop 并等待本进程自行退出（释放 pid 锁、还原窗口置顶、补 END 日志），
    超时才硬杀。本线程每秒检查一次，命中后完成清理再退出。"""

    def _worker():
        me = os.getpid()
        while True:
            pid = _stop_target_pid()
            if pid and pid != me:
                log(f"🛑 收到新一轮 pretask（pid={pid}）的接管请求，优雅退出")
                try:
                    release_launch_pid()
                except Exception:
                    pass
                try:
                    release_launcher_topmost()
                except Exception:
                    pass
                try:
                    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    with open(DEBUG_LOG, "a", encoding="utf-8") as f:
                        f.write(f"[{ts}] END code=0 (takeover by pid={pid}) "
                                f"elapsed={time.monotonic() - T_START:.0f}s\n")
                except Exception:
                    pass
                os._exit(0)
            time.sleep(1.0)

    t = threading.Thread(target=_worker, name="pretask-stop-watcher", daemon=True)
    t.start()
    return t

def reset_stale_launch():
    """单实例：结束上一次残留的本脚本进程（例如 MFA 停止任务时未被终止的旧 pretask），

    避免旧流程继续点击启动器或杀掉本轮新拉起的游戏/启动器。"""
    try:
        # 清理上次异常残留的接管请求文件，避免误触发本次的优雅退出
        if os.path.isfile(STOP_FILE):
            os.remove(STOP_FILE)
    except Exception:
        pass
    try:
        old = 0
        if os.path.isfile(RUN_PID_FILE):
            with open(RUN_PID_FILE, "r", encoding="utf-8") as f:
                old = int((f.read() or "0").strip() or 0)
        if old and old != os.getpid() and _is_script_pid(old, "launch_via_launcher.py"):
            log(f"ℹ️ 发现残留的旧 pretask 进程 pid={old}，先请求其优雅退出再接管")
            try:
                # 写接管请求：旧进程的后台监视线程会在 ≤2s 内完成清理并自行退出
                with open(STOP_FILE, "w", encoding="utf-8") as f:
                    f.write(str(os.getpid()))
            except Exception:
                pass
            deadline = time.time() + TAKEOVER_GRACE
            alive = True
            while time.time() < deadline:
                if not _is_script_pid(old, "launch_via_launcher.py"):
                    alive = False
                    break
                time.sleep(0.5)
            if alive:
                log(f"ℹ️ 旧 pretask {TAKEOVER_GRACE}s 内未优雅退出，强制结束")
                try:
                    p = psutil.Process(old)
                    p.terminate()
                    try:
                        p.wait(timeout=3)
                    except Exception:
                        pass
                    if _is_script_pid(old, "launch_via_launcher.py"):
                        p.kill()
                except Exception:
                    pass
    except Exception:
        pass
    try:
        with open(RUN_PID_FILE, "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    try:
        if os.path.isfile(STOP_FILE):
            os.remove(STOP_FILE)
    except Exception:
        pass

def release_launch_pid():
    try:
        if os.path.isfile(RUN_PID_FILE):
            # Windows 下不能删除仍被打开的文件：先读完并关闭句柄，再删除
            with open(RUN_PID_FILE, "r", encoding="utf-8") as f:
                content = (f.read() or "").strip()
            if content == str(os.getpid()):
                os.remove(RUN_PID_FILE)
    except Exception:
        pass


def is_win32_controller():
    """按 MFAAvalonia 注入的 PI_CONTROLLER 快照校验控制器类型。
    非 Win32 返回 (False, 原因)，pretask 应以退出码 0 跳过；
    未提供或解析失败时按 Win32 继续，不阻塞。"""
    raw = str(os.environ.get("PI_CONTROLLER") or "").strip()
    if not raw:
        return True, "未提供 PI_CONTROLLER（独立运行），按 Win32 控制器继续"
    try:
        info = json.loads(raw)
    except Exception:
        return True, "PI_CONTROLLER 无法解析，按 Win32 控制器继续"
    if not isinstance(info, dict):
        return True, "PI_CONTROLLER 非对象，按 Win32 控制器继续"
    typ = str(info.get("type") or info.get("Type") or "").strip()
    name = str(info.get("name") or info.get("Name") or "").strip()
    if typ and typ.lower() != "win32":
        return False, (f"当前控制器「{name or '未知'}」类型为 {typ}，"
                       "仅 Win32 控制器执行 pretask")
    return True, f"控制器「{name or '桌面端'}」类型 {typ or 'Win32'}"


def budget_left():
    """剩余总预算秒数（可能为 0）。"""
    return max(0, int(TOTAL_BUDGET - (time.monotonic() - T_START)))


def budget_exceeded():
    return budget_left() <= 0


# ---------- 快捷方式校验（跨设备适配：用户自建指向本机启动器的 lnk） ----------
def _lnk_targets(path):
    """粗解 .lnk，返回其中出现的所有本地路径（不依赖 pywin32）。
    快捷方式的目标路径是创建它的那台机器上的绝对路径，换设备必然失配，
    所以必须先解析出来做存在性检查，而不是 startfile 后干等超时。"""
    try:
        raw = open(path, "rb").read()
    except Exception:
        return []
    out = []
    for txt in (raw.decode("latin-1"), raw.decode("utf-16-le", "ignore")):
        for m in re.finditer(r"[A-Za-z]:\\[^\x00-\x1f<>|]{4,200}", txt):
            cand = m.group().rstrip()
            if cand not in out:
                out.append(cand)
    return out


def check_launcher_shortcut():
    """校验 moontonlauncher.lnk 是否适用于当前设备。
    返回 (ok, 消息)；消息为空表示一切正常。
    解析不出目标（特殊格式）时选择放行，交给后续超时兜底。"""
    if not os.path.isfile(LAUNCHER_LNK):
        return False, (
            f"未找到启动器快捷方式: {LAUNCHER_LNK}\n"
            "请右键你电脑上的沐瞳启动器 moontonlauncher.exe → 创建快捷方式，\n"
            "把快捷方式移动/重命名到脚本目录并命名为 moontonlauncher.lnk")
    targets = _lnk_targets(LAUNCHER_LNK)
    if not targets:
        return True, ""
    existing = [t for t in targets if os.path.exists(t)]
    if existing:
        return True, ""
    return False, (
        "快捷方式指向的目标在本机不存在: " + "; ".join(targets) + "\n"
        "该快捷方式可能是在别的电脑上创建的。请删除本目录下的 moontonlauncher.lnk，\n"
        "重新为【你本机】的沐瞳启动器创建快捷方式，移动到脚本目录并命名为 moontonlauncher.lnk")


def _display_info():
    """当前显示环境（分辨率 + 系统缩放），写进日志与失败现场，
    便于远程判断模板是否可能因缩放不同而失配。"""
    try:
        scale = ctypes.windll.shcore.GetScaleFactorForDevice(0)
    except Exception:
        scale = "?"
    try:
        size = pyautogui.size()
        return f"screen={size.width}x{size.height} scale={scale}%"
    except Exception:
        return f"screen=? scale={scale}%"


def cleanup_old_logs(days=LOG_RETENTION_DAYS):
    """只保留最近 N 天的运行痕迹：
      - pretask_run.log* / pretask_debug.log*（包装层与脚本自己的日志）
      - pretask_fail_*.zip（失败打包）
    按文件修改时间判断；正在写入的日志 mtime 是今天，不会被误删。"""
    cutoff = time.time() - days * 86400
    patterns = ("pretask_run.log*", "pretask_debug.log*", "pretask_fail_*.zip")
    # CACHE_DIR 是旧版打包位置，扫描只为清理遗留，不再新写入
    seen = set()
    for d in {LOG_DIR, SCRIPT_DIR, CACHE_DIR}:
        if not os.path.isdir(d):
            continue
        for pat in patterns:
            for f in glob.glob(os.path.join(d, pat)):
                if f in seen:
                    continue
                seen.add(f)
                try:
                    if os.path.getmtime(f) < cutoff:
                        os.remove(f)
                        log(f"🧹 已清理过期日志: {f}")
                except Exception as e:
                    log(f"⚠️ 清理失败 {f}: {e}")


# ---------- 失败时截图 + 打包 ----------
def dump_failure(reason=""):
    """
    运行失败时：
      1. 截一张当前屏幕图
      2. 把截图、日志、调试日志一起打包成 zip
      3. 输出到 LOG_DIR（agent 的 __pycache__，全部运行痕迹集中在这里）
    LOG_DIR 建不出来时已回落到脚本根目录（见 LOG_DIR 定义），
    被外部结束的失败什么痕迹都不留，所以打包路径绝不能整体跳过。
    """
    out_dir = LOG_DIR

    try:
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        work_dir = os.path.join(out_dir, f"pretask_fail_{timestamp}")
        os.makedirs(work_dir, exist_ok=True)

        # 1. 截图
        shot_path = os.path.join(work_dir, "screen.png")
        try:
            pyautogui.screenshot(shot_path)
            log(f"📷 已截图: {shot_path}")
        except Exception as e:
            log(f"⚠️ 截图失败: {e}")

        # 2. 收集日志
        log_files = [
            RUN_LOG,
            DEBUG_LOG,
            os.path.join(SCRIPT_DIR, "launch_via_launcher.log"),
        ]
        for lf in log_files:
            if os.path.isfile(lf):
                try:
                    shutil.copy2(lf, work_dir)
                except Exception as e:
                    log(f"⚠️ 复制日志失败 {lf}: {e}")

        # 3. 写一份说明
        info_path = os.path.join(work_dir, "reason.txt")
        with open(info_path, "w", encoding="utf-8") as f:
            f.write(f"失败时间: {timestamp}\n")
            f.write(f"失败原因: {reason}\n")
            f.write(f"cwd: {os.getcwd()}\n")
            f.write(f"__file__: {os.path.abspath(__file__)}\n")
            f.write(f"LAUNCHER_LNK: {LAUNCHER_LNK}\n")
            f.write(f"lnk 指向: {'; '.join(_lnk_targets(LAUNCHER_LNK)) or '(未解析出)'}\n")
            try:
                f.write(f"显示环境: {_display_info()}\n")
            except Exception:
                pass
            f.write("模板存在: " + ", ".join(
                f"{os.path.basename(t)}={os.path.isfile(t)}" for t in
                (BUTTON_IMAGE, UPDATE_BUTTON_IMAGE, CONFIRM_BUTTON_IMAGE)) + "\n")
            try:
                f.write(f"pyautogui.size(): {pyautogui.size()}\n")
            except Exception:
                pass

        # 4. 打包成 zip
        zip_path = os.path.join(out_dir, f"pretask_fail_{timestamp}.zip")
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, files in os.walk(work_dir):
                for name in files:
                    full = os.path.join(root, name)
                    rel = os.path.relpath(full, work_dir)
                    zf.write(full, rel)

        # 5. 删除临时目录，只留 zip
        shutil.rmtree(work_dir, ignore_errors=True)

        log(f"📦 已打包失败信息: {zip_path}")
    except Exception as e:
        log(f"⚠️ 打包失败: {e}")


# ---------- 结束指定名称的进程（使用项目已依赖的 psutil） ----------
def kill_process_by_name(name):
    """结束所有名为 name 的进程，返回是否至少结束了一个。"""
    killed = False
    for proc in psutil.process_iter(["name"]):
        try:
            if proc.info["name"] and proc.info["name"].lower() == name.lower():
                proc.kill()
                killed = True
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return killed


def process_running(name):
    for proc in psutil.process_iter(["name"]):
        try:
            if proc.info["name"] and proc.info["name"].lower() == name.lower():
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return False


def close_game_process():
    try:
        if kill_process_by_name(GAME_PROCESS_NAME):
            log(f"✅ 已关闭游戏进程: {GAME_PROCESS_NAME}")
            time.sleep(2)
        else:
            log(f"ℹ️ 游戏进程未运行: {GAME_PROCESS_NAME}")
        return True
    except Exception as e:
        log(f"❌ 关闭进程异常: {e}")
        return False


def close_launcher_process():
    try:
        if kill_process_by_name(LAUNCHER_PROCESS_NAME):
            log(f"✅ 已关闭启动器进程: {LAUNCHER_PROCESS_NAME}")
        else:
            log(f"ℹ️ 启动器进程未运行: {LAUNCHER_PROCESS_NAME}")
        return True
    except Exception as e:
        log(f"❌ 关闭启动器进程异常: {e}")
        return False


# ---------- 按钮模板匹配（优先 OpenCV，失败回退 pyautogui） ----------
class ButtonMatcher:
    def __init__(self, image_path, confidence=CONFIDENCE):
        self.image_path = image_path
        self.confidence = confidence
        self.cv2 = None
        self.np = None
        self.template = None
        self.th = self.tw = 0
        self._load()

    def _load(self):
        if not os.path.isfile(self.image_path):
            log(f"ℹ️ 按钮模板不存在: {self.image_path}")
            return
        try:
            import cv2 as _cv2
            import numpy as _np
            self.cv2, self.np = _cv2, _np
            self.template = _cv2.imread(self.image_path)
            if self.template is not None:
                self.th, self.tw = self.template.shape[:2]
                log(f"🖼️ 已加载模板 {os.path.basename(self.image_path)}: {self.tw}x{self.th}")
        except Exception as e:
            log(f"ℹ️ 未启用 OpenCV（{e}），回退 pyautogui.locate")
            self.template = None

    def match(self, screen_img):
        """在给定截图上查找按钮，返回 (found, (cx, cy) 或 None, score)。"""
        # OpenCV 路径
        if self.template is not None:
            try:
                screen_np = self.cv2.cvtColor(self.np.array(screen_img), self.cv2.COLOR_RGB2BGR)
                res = self.cv2.matchTemplate(screen_np, self.template, self.cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = self.cv2.minMaxLoc(res)
                if max_val >= self.confidence:
                    cx = max_loc[0] + self.tw // 2
                    cy = max_loc[1] + self.th // 2
                    return True, (int(cx), int(cy)), float(max_val)
                return False, None, float(max_val)
            except Exception as e:
                log(f"⚠️ OpenCV 匹配出错，本次回退 pyautogui: {e}")
        # pyautogui 回退
        try:
            box = pyautogui.locate(self.image_path, screen_img, confidence=self.confidence)
            if box:
                c = pyautogui.center(box)
                return True, (int(c.x), int(c.y)), 0.0
        except Exception:
            pass
        return False, None, 0.0


# ---------- 窗口：查找 / 前台 / 拉起 ----------
def get_launcher_windows():
    try:
        return gw.getWindowsWithTitle(WINDOW_TITLE_KEYWORD)
    except Exception as e:
        log(f"⚠️ 获取窗口出错: {e}")
        return []


# ---------- Win32 窗口置顶 / 前台（ctypes 直接调 user32，不依赖 pywin32） ----------
_user32 = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

SW_SHOW = 5
SW_RESTORE = 9
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
VK_MENU = 0x12
KEYEVENTF_KEYUP = 0x0002

_HWND_TOPMOST = ctypes.c_void_p(-1)
_HWND_NOTOPMOST = ctypes.c_void_p(-2)

# 显式声明参数类型：64 位下句柄是 8 字节，不声明会被 ctypes 截断成 32 位导致调用失败
_user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
_user32.SetWindowPos.restype = ctypes.c_bool
_user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
_user32.GetWindowLongW.restype = ctypes.c_long
_user32.IsWindow.argtypes = [ctypes.c_void_p]
_user32.IsWindow.restype = ctypes.c_bool
_user32.IsIconic.argtypes = [ctypes.c_void_p]
_user32.IsIconic.restype = ctypes.c_bool
_user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
_user32.ShowWindow.restype = ctypes.c_bool
_user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
_user32.SetForegroundWindow.restype = ctypes.c_bool
_user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
_user32.BringWindowToTop.restype = ctypes.c_bool
_user32.GetForegroundWindow.restype = ctypes.c_void_p
_user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
_user32.GetWindowThreadProcessId.restype = ctypes.c_uint
_user32.AttachThreadInput.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_bool]
_user32.AttachThreadInput.restype = ctypes.c_bool
_user32.SetActiveWindow.argtypes = [ctypes.c_void_p]
_user32.SetActiveWindow.restype = ctypes.c_void_p
_user32.SetFocus.argtypes = [ctypes.c_void_p]
_user32.SetFocus.restype = ctypes.c_void_p
_user32.keybd_event.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_uint, ctypes.c_void_p]
_user32.SwitchToThisWindow.argtypes = [ctypes.c_void_p, ctypes.c_bool]
_user32.SwitchToThisWindow.restype = None
_kernel32.GetCurrentThreadId.restype = ctypes.c_uint

# 被本脚本置顶的启动器窗口句柄集合；点击“开始”后 / 脚本退出时据此取消置顶
_PINNED_HWNDS = set()


def _hwnd_of(win):
    """从 pygetwindow 的窗口对象取 Win32 句柄（不同版本属性名不同）。"""
    if not win:
        return None
    return getattr(win, "_hWnd", None) or getattr(win, "hwnd", None) or None


def _is_window(hwnd):
    try:
        return bool(hwnd) and bool(_user32.IsWindow(hwnd))
    except Exception:
        return False


def _is_topmost(hwnd):
    try:
        return bool(_user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
    except Exception:
        return False


def _set_topmost(hwnd, on=True):
    """置顶 / 取消置顶，返回是否成功。"""
    if not _is_window(hwnd):
        return False
    try:
        if on:
            ok = bool(_user32.SetWindowPos(
                hwnd, _HWND_TOPMOST, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW))
            if ok:
                _PINNED_HWNDS.add(hwnd)
            return ok
        # 取消置顶用 SWP_NOACTIVATE：别把焦点抢回启动器，游戏窗口要接管前台
        ok = bool(_user32.SetWindowPos(
            hwnd, _HWND_NOTOPMOST, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE))
        _PINNED_HWNDS.discard(hwnd)
        return ok
    except Exception as e:
        log(f"⚠️ {'置顶' if on else '取消置顶'}失败: {e}")
        return False


def release_launcher_topmost():
    """取消启动器置顶。点击“开始”之后 / 脚本退出时必须调用：
    启动器若仍置顶，会一直盖在随后启动的游戏窗口上面，后续识别全乱。"""
    hwnds = list(_PINNED_HWNDS)
    _PINNED_HWNDS.clear()
    released = 0
    for hwnd in hwnds:
        try:
            if _is_window(hwnd) and _is_topmost(hwnd):
                _user32.SetWindowPos(hwnd, _HWND_NOTOPMOST, 0, 0, 0, 0,
                                     SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                released += 1
        except Exception as e:
            log(f"⚠️ 取消启动器置顶失败: {e}")
    if released:
        log("📌 已取消启动器置顶")


def _bring_to_foreground(hwnd):
    """把窗口抢到前台并返回是否确认成功。

    后台进程直接调 SetForegroundWindow 会被系统前台锁静默拒绝（返回 0），
    pygetwindow 的 win.activate() 底层就是它，同样无效。这里：
      1) 已经是前台：直接成功；
      2) 附加到当前前台线程的输入队列 + 模拟一次 Alt 按键解除前台锁；
      3) SetForegroundWindow / BringWindowToTop / SetActiveWindow；
      4) 仍不行再用 SwitchToThisWindow 兜底。
    """
    try:
        if _user32.GetForegroundWindow() == hwnd:
            return True
        fg = _user32.GetForegroundWindow()
        cur_tid = _kernel32.GetCurrentThreadId()
        tids = set()
        for h in (fg, hwnd):
            if h:
                tid = _user32.GetWindowThreadProcessId(h, None)
                if tid and tid != cur_tid:
                    tids.add(tid)
        attached = []
        for tid in tids:
            try:
                if _user32.AttachThreadInput(cur_tid, tid, True):
                    attached.append(tid)
            except Exception:
                pass
        try:
            _user32.keybd_event(VK_MENU, 0, 0, None)
            _user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, None)
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
            _user32.SetActiveWindow(hwnd)
            _user32.SetFocus(hwnd)
        finally:
            for tid in attached:
                try:
                    _user32.AttachThreadInput(cur_tid, tid, False)
                except Exception:
                    pass
        if _user32.GetForegroundWindow() != hwnd:
            try:
                _user32.SwitchToThisWindow(hwnd, True)
            except Exception:
                pass
        return _user32.GetForegroundWindow() == hwnd
    except Exception:
        return False


def keep_launcher_visible(win):
    """恢复最小化并把启动器置顶（不抢前台）。返回是否置顶成功。

    为什么必须置顶：脚本靠整屏截图做模板匹配、靠模拟鼠标点击按钮。只要启动器
    被别的窗口（浏览器 / MFA 主界面 / 聊天窗口）盖住，截图里就找不到按钮，
    或者点击落到遮挡窗口上，任务会无故卡住。
    等待界面/更新期间每轮轮询只置顶、不抢焦点，避免反复打断用户正在进行的操作；
    真正抢前台放到点击按钮之前做。"""
    hwnd = _hwnd_of(win)
    if not hwnd:
        return False
    try:
        if win.isMinimized:
            win.restore()
    except Exception:
        pass
    try:
        if _user32.IsIconic(hwnd):
            _user32.ShowWindow(hwnd, SW_RESTORE)
        else:
            _user32.ShowWindow(hwnd, SW_SHOW)
    except Exception:
        pass
    return _set_topmost(hwnd, True)


def force_foreground(win):
    """恢复显示 + 置顶 + 抢占前台（真正点击按钮之前调用）。返回是否确认成功。"""
    hwnd = _hwnd_of(win)
    if not hwnd:
        return False
    top_ok = keep_launcher_visible(win)
    fg_ok = _bring_to_foreground(hwnd)
    return top_ok or fg_ok


def ensure_launcher_on_top():
    """截图前调用：把现有启动器窗口恢复显示并置顶，返回是否成功（找不到窗口返回 False）。

    启动器只要不在最前面，整屏截图就可能拍不到它，模板匹配直接失效。所以每次
    截图前都重新置顶一次——它可能被用户切走、被启动器自己取消，或者最小化。"""
    wins = get_launcher_windows()
    if not wins:
        return False
    ok = True
    for w in wins:
        if not keep_launcher_visible(w):
            ok = False
    return ok


def wait_for_launcher_window(timeout=LAUNCHER_WAIT_TIMEOUT):
    log(f"⏳ 等待启动器窗口（标题含 '{WINDOW_TITLE_KEYWORD}'，超时 {timeout}s）...")
    start = time.time()
    last_progress = 0
    while time.time() - start < timeout:
        wins = get_launcher_windows()
        if wins:
            ok = force_foreground(wins[0])
            time.sleep(1)
            if ok:
                log(f"✅ 已置顶并激活启动器窗口: {wins[0].title}")
            else:
                log(f"⚠️ 已找到启动器窗口但置顶/激活未确认: {wins[0].title}")
            return True
        elapsed = int(time.time() - start)
        if elapsed - last_progress >= 5:
            log(f"⏳ 等待启动器... {elapsed}s")
            last_progress = elapsed
        time.sleep(1)
    log(f"⚠️ 等待启动器窗口超时（{timeout}s）")
    return False


def ensure_launcher_present(allow_relaunch=True):
    """确保启动器窗口存在、可见且置顶；窗口/进程缺失时按需重新拉起。返回 bool。

    这里只做“可见 + 置顶”，不抢前台：等待界面/更新期间每隔几秒跑一轮轮询，
    每轮都抢焦点会打断用户操作；抢前台由点击前的 _click_launcher_button 负责。"""
    wins = get_launcher_windows()
    if wins:
        ensure_launcher_on_top()
        return True

    # 没有窗口：先看进程在不在
    if process_running(LAUNCHER_PROCESS_NAME):
        time.sleep(2)
        wins = get_launcher_windows()
        if wins:
            ensure_launcher_on_top()
            return True
        return False  # 进程在但窗口还没出来（更新/加载中）

    # 进程也不在：允许的话重新拉起
    if allow_relaunch:
        log("🔁 启动器进程不存在，重新拉起...")
        try:
            os.startfile(LAUNCHER_LNK)
        except Exception as e:
            log(f"⚠️ 重新拉起启动器失败: {e}")
            return False
        return wait_for_launcher_window(LAUNCHER_WAIT_TIMEOUT)
    return False


def relaunch_launcher():
    """关闭可能卡死的启动器进程后重新拉起，等窗口出现（等待时长受总预算约束）。"""
    log("🔁 关闭启动器进程并重新拉起...")
    close_launcher_process()
    time.sleep(3)
    try:
        os.startfile(LAUNCHER_LNK)
    except Exception as e:
        log(f"❌ 重新拉起失败: {e}")
        return False
    return wait_for_launcher_window(min(LAUNCHER_WAIT_TIMEOUT, max(1, budget_left())))


# ---------- 核心状态机：等待“开始”可点，期间处理“更新” ----------
def _click_at(x, y):
    """光标先移到目标位置、稍停，再按下左键（比一步瞬移+点击更稳）。"""
    pyautogui.moveTo(x, y, duration=0.05)
    time.sleep(0.1)
    pyautogui.click()


def _click_launcher_button(x, y):
    """点击启动器上的按钮：先把启动器提到最前（置顶 + 抢前台）再点。"""
    wins = get_launcher_windows()
    if wins:
        force_foreground(wins[0])
        time.sleep(0.15)
    _click_at(x, y)


def click_start_and_verify(pos, start_matcher):
    """点击“开始”并确认点击真正生效，返回 True/False。

    为什么要确认：启动器不在最前面时，第一次点击可能只起到“激活窗口”的作用，
    按钮本身不响应；若还有别的窗口盖在上面，点击更是直接落到别人身上。
    所以点完之后观察一段时间：游戏进程出现，或“开始”按钮从画面上消失
    （启动器已切到启动中界面 / 自己收起），才算生效；没生效就重新置顶再点，
    最多 CLICK_VERIFY_ATTEMPTS 次，避免干等 180 秒才补点。"""
    for attempt in range(1, CLICK_VERIFY_ATTEMPTS + 1):
        try:
            _click_launcher_button(pos[0], pos[1])
        except Exception as e:
            log(f"⚠️ 点击“开始”失败（第 {attempt} 次）: {e}")
            time.sleep(POLL_INTERVAL)
            continue
        log(f"🖱️ 已点击“开始” {pos}（第 {attempt}/{CLICK_VERIFY_ATTEMPTS} 次），确认是否生效...")

        t_click = time.time()
        last_check = t_click
        while time.time() - t_click < CLICK_VERIFY_TIMEOUT:
            if process_running(GAME_PROCESS_NAME):
                log("✅ 点击已生效：游戏进程已出现")
                return True
            # 启动器窗口消失/收起不能直接当作点击生效：只有游戏进程出现，
            # 或截图确认“开始”按钮离开就绪状态才算成功，否则交给外层恢复流程
            now = time.time()
            if now - last_check >= CLICK_VERIFY_OCR_INTERVAL and get_launcher_windows():
                last_check = now
                ensure_launcher_on_top()
                try:
                    still_there, _, _ = start_matcher.match(pyautogui.screenshot())
                except Exception as e:
                    log(f"⚠️ 验证截图失败: {e}")
                    still_there = True
                if not still_there:
                    log("✅ 点击已生效：启动器已离开“开始”界面")
                    return True
            time.sleep(0.5)

        log(f"⚠️ 第 {attempt} 次点击后 {CLICK_VERIFY_TIMEOUT}s 内无反应（游戏进程未出现、"
              f"“开始”按钮仍在），重新置顶后再试")
        time.sleep(CLICK_RETRY_INTERVAL)

    log("⛔ 多次点击“开始”均未生效")
    return False


def wait_ready_and_launch():
    """
    轮询启动器界面，直到可以点击“开始”：
      - 找到“开始” -> 点击并返回 True
      - 找到“更新” -> 点击一次（带冷却），随后继续等待“开始”出现（即等待更新完成）
      - 两者都没有 -> 视为更新中/加载中，继续等待
    返回 True 表示已成功点击“开始”。
    """
    start_matcher = ButtonMatcher(BUTTON_IMAGE)
    update_matcher = ButtonMatcher(UPDATE_BUTTON_IMAGE)
    confirm_matcher = ButtonMatcher(CONFIRM_BUTTON_IMAGE)

    if start_matcher.template is None and not os.path.isfile(BUTTON_IMAGE):
        log(f"❌ 开始按钮模板缺失，无法继续: {BUTTON_IMAGE}")
        return False

    t0 = time.time()
    # 双重上限：本阶段自己的 READY_TIMEOUT，以及整次运行的总预算。
    # MFA 的 pretask 没有超时，这里不主动收敛的话卡住就是无限等。
    # 注意两种时钟不能混：T_START 是 monotonic，t0 是 epoch，
    # 直接 min(T_START+TOTAL_BUDGET, t0+READY_TIMEOUT) 会永远选中
    # monotonic 那个（数值小得多），deadline 落在"过去"，循环一次都不跑。
    deadline = min(t0 + READY_TIMEOUT, time.time() + budget_left())
    stuck_since = None      # 启动器开始"不正常"的时刻（None=当前正常）
    relaunch_count = 0
    last_update_click = 0.0
    last_update_pos = None       # 上一次点“更新”的坐标
    last_confirm_click = 0.0
    update_clicked = False
    last_progress = 0.0

    while time.time() < deadline:
        # 保证启动器窗口可见并置于前台；持续不正常就判卡死，关闭重拉（有次数上限）
        if ensure_launcher_present():
            stuck_since = None
        else:
            if stuck_since is None:
                stuck_since = time.time()
            elif time.time() - stuck_since >= LAUNCHER_STUCK_TIMEOUT:
                if relaunch_count >= LAUNCHER_RELAUNCH_MAX:
                    log(f"⛔ 启动器重拉 {relaunch_count} 次仍未正常出现，放弃等待")
                    return False
                relaunch_count += 1
                log(f"🔄 启动器已 {LAUNCHER_STUCK_TIMEOUT}s 未正常出现"
                      f"（第 {relaunch_count}/{LAUNCHER_RELAUNCH_MAX} 次重拉）")
                stuck_since = None
                if not relaunch_launcher():
                    stuck_since = time.time()   # 重拉也没起：重新计时，到点再试或放弃
                continue
            time.sleep(POLL_INTERVAL)
            continue

        time.sleep(0.3)
        # 截图前置顶：启动器可能被用户切走、被自己取消置顶或最小化；不在最前面时
        # 整屏截图拍不到按钮，模板匹配直接失效
        ensure_launcher_on_top()
        try:
            screen = pyautogui.screenshot()
        except Exception as e:
            log(f"⚠️ 截图失败: {e}")
            time.sleep(POLL_INTERVAL)
            continue

        s_found, s_pos, s_score = start_matcher.match(screen)
        c_found, c_pos, c_score = confirm_matcher.match(screen)
        u_found, u_pos, u_score = update_matcher.match(screen)

        now = time.time()

        # 1) 优先“开始”
        if s_found:
            log(f"🎯 找到“开始”按钮 {s_pos}（分数 {s_score:.3f}），点击！")
            if click_start_and_verify(s_pos, start_matcher):
                # 游戏即将接管前台：启动器继续置顶会盖住游戏窗口，必须立刻取消
                release_launcher_topmost()
                return True
            log("⛔ 点击“开始”按钮始终无响应，终止等待")
            return False

        # 2) 更新确认弹窗（“发现新版本…是否立即更新?”）——点“确定”
        if c_found:
            if now - last_confirm_click >= CONFIRM_RECLICK_COOLDOWN:
                log(f"✅ 检测到更新确认弹窗，点“确定” {c_pos}（分数 {c_score:.3f}）")
                try:
                    _click_launcher_button(c_pos[0], c_pos[1])
                    last_confirm_click = now
                except Exception as e:
                    log(f"⚠️ 点击“确定”失败: {e}")

        # 3) 更新按钮（仅在没有确认弹窗时才点，避免点被弹窗遮住的“更新”）
        #    冷却拉长到 5 分钟，且要求按钮位置与上次点击一致（±20px）——
        #    下载进行中界面往往仍显示“更新”，反复点会把下载打断。
        elif u_found:
            same_spot = (last_update_pos is None
                         or abs(u_pos[0] - last_update_pos[0]) <= 20
                         and abs(u_pos[1] - last_update_pos[1]) <= 20)
            if now - last_update_click >= UPDATE_RECLICK_COOLDOWN and same_spot:
                log(f"🔄 检测到“更新”按钮 {u_pos}（分数 {u_score:.3f}），点击，等待更新完成...")
                try:
                    _click_launcher_button(u_pos[0], u_pos[1])
                    last_update_click = now
                    last_update_pos = u_pos
                    update_clicked = True
                except Exception as e:
                    log(f"⚠️ 点击“更新”失败: {e}")

        # 进度日志
        elapsed = int(time.time() - t0)
        if elapsed - last_progress >= PROGRESS_LOG_INTERVAL:
            state = "更新/安装中（等待“开始”出现）" if update_clicked else "等待界面就绪"
            log(f"⏳ {state}... 已等待 {elapsed}s / 上限 {READY_TIMEOUT}s")
            last_progress = elapsed

        time.sleep(POLL_INTERVAL)

    if budget_exceeded():
        log(f"⛔ 总时间预算耗尽（{TOTAL_BUDGET}s），主动失败以便上层重试")
    else:
        log(f"⚠️ 等待“开始”按钮超时（{READY_TIMEOUT}s），更新可能未完成")
    return False


# ---------- 等待游戏进程 ----------
def wait_for_game_process(timeout=GAME_WAIT_TIMEOUT):
    timeout = min(timeout, max(1, budget_left()))
    log(f"⏳ 等待游戏进程加载（超时 {timeout} 秒）...")
    log(f"💡 检测进程: {GAME_PROCESS_NAME}")
    start = time.time()
    last_progress = 0
    while time.time() - start < timeout:
        if process_running(GAME_PROCESS_NAME):
            log(f"✅ 游戏进程已启动: {GAME_PROCESS_NAME}")
            log("⏳ 等待窗口完全加载...")
            time.sleep(5)
            return True
        elapsed = int(time.time() - start)
        if elapsed - last_progress >= 10:
            log(f"⏳ 已等待 {elapsed} 秒...")
            last_progress = elapsed
        time.sleep(2)
    log(f"⚠️ 等待游戏进程超时（{timeout} 秒）")
    return False


# ---------- 主流程 ----------
def main():
    log("=" * 50)
    log("🎯 启动器预处理 - 启动游戏并等待加载")
    log("=" * 50)

    # 仅 Win32 控制器执行（安卓端等其它控制器直接跳过，不视为失败）
    ok_ctrl, msg_ctrl = is_win32_controller()
    if not ok_ctrl:
        log(f"ℹ️ {msg_ctrl}，跳过")
        return 0
    log(f"ℹ️ {msg_ctrl}")

    if budget_exceeded():
        log("⛔ 进入 main 时总预算已耗尽（异常）")
        return 2

    # 0. 清理过期日志（只保留最近 LOG_RETENTION_DAYS 天）
    cleanup_old_logs()

    # 0.5 显示环境记录 + 快捷方式校验（换设备最常见的两个失败点前置）
    log(f"🖥️ 显示环境: {_display_info()}")
    ok, msg = check_launcher_shortcut()
    if not ok:
        log(f"❌ {msg}")
        dump_failure("启动器快捷方式无效:\n" + msg)
        return 3

    # 1. 关闭已有游戏进程
    log("🔍 检查并关闭游戏进程...")
    close_game_process()

    # 1.5 关闭已在运行的启动器进程，等它完全退出
    log("🔍 检查并关闭启动器进程...")
    close_launcher_process()
    log("⏳ 等待 3 秒...")
    time.sleep(3)

    # 2. 启动沐瞳启动器
    log("🚀 启动沐瞳启动器...")
    log(f"📂 路径: {LAUNCHER_LNK}")
    try:
        os.startfile(LAUNCHER_LNK)
    except Exception as e:
        log(f"❌ 启动启动器失败: {e}")
        dump_failure(f"os.startfile 启动启动器失败: {e}")
        return 1

    # 3. 等待启动器窗口；没按时出现就关闭重拉一次，再不行才终止
    if not wait_for_launcher_window(LAUNCHER_WAIT_TIMEOUT):
        log("⚠️ 启动器窗口未按时出现，尝试关闭重拉...")
        if not relaunch_launcher():
            log("❌ 重新拉起后启动器仍未出现，终止")
            dump_failure("启动器两次未能正常启动")
            return 1
    time.sleep(2)

    # 4. 等待界面就绪 / 处理更新 / 点击开始
    log("🔍 等待界面就绪 / 处理更新...")
    if not wait_ready_and_launch():
        dump_failure("等待“开始”按钮失败（可能更新未完成或界面异常）")
        return 1
    log("🎮 游戏启动指令已发出！")

    # 5. 等待游戏进程加载（失败则补点一次“开始”再等）
    if not wait_for_game_process(GAME_WAIT_TIMEOUT):
        log("🔁 未检测到游戏进程，尝试再点一次“开始”...")
        ensure_launcher_present()
        try:
            m = ButtonMatcher(BUTTON_IMAGE)
            ensure_launcher_on_top()          # 截图前置顶，确保拍得到启动器
            ok, pos, _ = m.match(pyautogui.screenshot())
            if ok:
                _click_launcher_button(pos[0], pos[1])
                log(f"🖱️ 已补点击“开始”: {pos}")
        except Exception as e:
            log(f"⚠️ 补点击失败: {e}")
        finally:
            release_launcher_topmost()        # 补点结束同样取消置顶，别盖住游戏窗口
        if not wait_for_game_process(GAME_WAIT_TIMEOUT):
            dump_failure("等待游戏进程超时（点击开始后未检测到游戏进程）")
            return 1

    log("✅ 游戏已完全加载，预处理完成")
    return 0


# ---------- 入口 ----------
_EXIT_CODE = None


def _log_exit(*_a):
    """atexit 兜底：无论正常返回、异常还是上层强杀（SIGTERM 路径），
    都先取消启动器置顶、再在调试日志里留一行结束记录。TerminateProcess 强杀时
    不会执行——那种情况由包装器的 END rc= 行兜底。"""
    try:
        release_launcher_topmost()
    except Exception:
        pass
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8") as f:
            ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            f.write(f"[{ts}] END code={_EXIT_CODE} elapsed={time.monotonic() - T_START:.0f}s\n")
    except Exception:
        pass


if __name__ == "__main__":
    import atexit
    import signal

    def _signal_exit(signum, frame):
        raise KeyboardInterrupt

    # Ctrl+C / CTRL_BREAK / 终止信号统一转为 KeyboardInterrupt，走下面的优雅退出
    for _sig_name in ("SIGINT", "SIGBREAK", "SIGTERM"):
        try:
            signal.signal(getattr(signal, _sig_name), _signal_exit)
        except Exception:
            pass

    atexit.register(_log_exit)
    atexit.register(release_launch_pid)
    reset_stale_launch()
    start_stop_watcher()
    try:
        code = main()
    except KeyboardInterrupt:
        log("⚠️ 收到中断信号（Ctrl+C / 接管），优雅退出")
        code = 130
    except Exception:
        import traceback
        try:
            with open(DEBUG_LOG, "a", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        except Exception:
            pass
        dump_failure("脚本抛出未捕获异常")
        code = 2
    _EXIT_CODE = code
    sys.exit(code)
