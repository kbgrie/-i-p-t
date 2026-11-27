import requests
import json
from datetime import datetime
import os
import random
import time
import sys
import msvcrt
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import ctypes
import subprocess
import winreg

# Enable ANSI escape codes on Windows
if sys.platform == 'win32':
    kernel32 = ctypes.windll.kernel32
    kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)

# User Agent mặc định cho Roblox
DEFAULT_USER_AGENT = "Roblox/2.624.577 (iPhone; CPU iPhone OS 17_4_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"

# Thread lock cho việc ghi file
file_lock = threading.Lock()

def log_info(message):
    """In log với timestamp theo format: HH:MM:SS | INFO | message"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    print(f"{timestamp} | INFO | {message}")

def read_proxies_from_file(file_path):
    """Đọc proxy từ file theo format login:password@hostname:port"""
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            proxies = []
            for line in file.readlines():
                line = line.strip()
                # Bỏ qua dòng trống và dòng comment
                if line and not line.startswith('#'):
                    proxies.append(line)
            return proxies
    except Exception as e:
        log_info(f"Error reading proxy file: {e}")
        return []

def create_proxy_file_if_not_exists(proxy_file):
    """Tạo file proxies.txt nếu chưa tồn tại"""
    if not os.path.exists(proxy_file):
        log_info(f"Creating file {os.path.basename(proxy_file)}...")
        with open(proxy_file, 'w', encoding='utf-8') as file:
            file.write("# Thêm các proxy vào đây theo format: login:password@hostname:port\n")
            file.write("# Ví dụ:\n")
            file.write("# user123:pass456@192.168.1.100:8080\n")
            file.write("# mylogin:mypass@proxy.example.com:3128\n")
            file.write("\n")
        log_info(f"Created file {os.path.basename(proxy_file)}")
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
    except:
        return False

def get_csrf_token(session, headers):
    """Get X-CSRF-TOKEN required for some API requests"""
    try:
        response = session.post("https://auth.roblox.com/v2/logout", headers=headers)
        if "x-csrf-token" in response.headers:
            return response.headers["x-csrf-token"]
        else:
            return None
    except Exception as e:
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
    except:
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
        
        # Set the cookie to session
        session.cookies.set('.ROBLOSECURITY', cookie, domain='.roblox.com')
        
        # Delay ngẫu nhiên ngắn
        delay = random.uniform(0.1, 0.3)
        time.sleep(delay)
        
        # Get CSRF token
        csrf_token = get_csrf_token(session, headers)
        if not csrf_token:
            return False, "Failed to get CSRF token"
        
        headers['X-CSRF-TOKEN'] = csrf_token
        
        # Change password with current password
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
            # First, extract new cookie from password change response
            new_cookie_from_change = None
            for cookie_obj in r.cookies:
                if cookie_obj.name == '.ROBLOSECURITY':
                    new_cookie_from_change = cookie_obj.value
                    break
            
            # Use the new cookie for refresh process, or fallback to original
            cookie_to_refresh = new_cookie_from_change if new_cookie_from_change else cookie
            
            # Create a new session with the updated cookie for refresh
            refresh_session = requests.Session()
            if proxy_config:
                refresh_session.proxies.update(proxy_config)
            refresh_session.cookies.set('.ROBLOSECURITY', cookie_to_refresh, domain='.roblox.com')
            
            # Update headers with the new cookie
            refresh_headers = headers.copy()
            refresh_headers['Cookie'] = f'.ROBLOSECURITY={cookie_to_refresh}'
            
            # Small delay
            time.sleep(0.2)
            
            # Try to refresh the cookie with the new session
            refreshed_cookie = refresh_cookie(refresh_session, refresh_headers, csrf_token)
            if refreshed_cookie:
                return True, refreshed_cookie
            else:
                return True, cookie_to_refresh
        elif r.status_code == 429:
            # Xử lý throttling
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
            except:
                return False, "403 - Invalid current password or cookie"
        else:
            try:
                error_data = r.json()
                error_msg = error_data.get('errors', [{}])[0].get('message', 'API Error: ' + str(r.status_code))
                return False, f"Error: {error_msg}"
            except:
                return False, f"Error: Status code {r.status_code}"
            
    except Exception as e:
        return False, f"Connection Error: {str(e)}"

def get_script_dir():
    """Get the directory where the executable/script is located"""
    # Nuitka onefile - use __nuitka_binary_dir
    if '__nuitka_binary_dir' in dir():
        return __nuitka_binary_dir
    # Alternative for Nuitka - check NUITKA_ONEFILE_PARENT
    if 'NUITKA_ONEFILE_PARENT' in os.environ:
        return os.path.dirname(os.environ['NUITKA_ONEFILE_PARENT'])
    # PyInstaller
    if getattr(sys, 'frozen', False):
        return os.path.dirname(os.path.abspath(sys.executable))
    # Use sys.argv[0] as fallback for compiled exe
    exe_path = os.path.abspath(sys.argv[0])
    if exe_path.endswith('.exe'):
        return os.path.dirname(exe_path)
    # Regular Python script
    return os.path.dirname(os.path.abspath(__file__))

def save_cookie(username, new_password, new_cookie):
    try:
        cookie_file = os.path.join(get_script_dir(), "cookie.txt")
        
        with file_lock:  # Thread-safe file writing
            with open(cookie_file, "a", encoding="utf-8") as f:
                line_to_write = f"{username}:{new_password}:{new_cookie}\n"
                f.write(line_to_write)
                f.flush()  # Force write to disk
        
        return True
    except Exception as e:
        write_log(f"Error saving cookie for {username}: {str(e)}")
        return False

def create_cookie_file():
    try:
        cookie_file = os.path.join(get_script_dir(), "cookie.txt")
        if not os.path.exists(cookie_file):
            # Tạo file trống không có header
            with open(cookie_file, 'w', encoding='utf-8') as f:
                f.write("")  # Tạo file trống
            print(f"Created cookie.txt at {cookie_file}")
        else:
            print(f"Cookie file already exists at {cookie_file}")
        return True
    except Exception as e:
        print(f"Error creating cookie file: {str(e)}")
        return False

def create_accounts_file():
    try:
        accounts_file = os.path.join(get_script_dir(), "accounts.txt")
        if not os.path.exists(accounts_file):
            with open(accounts_file, "w", encoding="utf-8") as f:
                f.write("# Roblox Accounts Format: username:password:cookie\n\n")
            print(f"Created accounts.txt at {accounts_file}")
        return True
    except Exception as e:
        print(f"Error creating accounts file: {str(e)}")
        return False

def read_accounts():
    try:
        accounts_file = os.path.join(get_script_dir(), "accounts.txt")
        
        if not os.path.exists(accounts_file):
            return []
        
        accounts = []
        with open(accounts_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    parts = line.split(":", 2)
                    if len(parts) == 3:
                        username, password, cookie = parts
                        accounts.append({
                            "username": username.strip(),
                            "password": password.strip(),
                            "cookie": cookie.strip()
                        })
        return accounts
    except Exception as e:
        write_log(f"Error reading accounts: {str(e)}")
        return []

def generate_password(custom_password=None, prefix="TD"):
    if custom_password:
        return custom_password
    # Nếu prefix > 3 ký tự, giảm số lượng số ngẫu nhiên
    # Mặc định: 2 ký tự prefix + 9 số = 11 ký tự
    # Nếu prefix dài hơn, giảm số để giữ tổng ~11 ký tự
    base_length = 11
    num_digits = max(4, base_length - len(prefix))  # Tối thiểu 4 số
    random_num = ''.join([str(random.randint(0, 9)) for _ in range(num_digits)])
    return f"{prefix}{random_num}"

def write_log(message):
    try:
        log_file = os.path.join(get_script_dir(), "log.txt")
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with file_lock:  # Thread-safe log writing
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] {message}\n")
    except:
        pass

def non_blocking_input(prompt, timeout=30):
    """
    Hàm nhập liệu không chặn chương trình
    Trả về chuỗi nhập vào hoặc None nếu hết thời gian
    """
    print(prompt, end="", flush=True)
    start_time = time.time()
    input_chars = []
    
    while True:
        if msvcrt.kbhit():  # Kiểm tra nếu có phím được nhấn
            char = msvcrt.getch().decode('utf-8', errors='ignore')
            
            # Nếu nhấn Enter
            if char == '\r':
                print()  # Xuống dòng
                return ''.join(input_chars)
            
            # Nếu nhấn Backspace
            elif char == '\b':
                if input_chars:
                    input_chars.pop()
                    # Xóa ký tự từ màn hình
                    print('\b \b', end='', flush=True)
            
            # Các ký tự bình thường
            else:
                input_chars.append(char)
                print(char, end='', flush=True)
            
        # Kiểm tra timeout
        if time.time() - start_time > timeout:
            print("\nThời gian nhập liệu đã hết!")
            return None
        
        # Ngủ một chút để giảm tải CPU
        time.sleep(0.01)

def process_single_account_threaded(args):
    """Xử lý một account trong thread riêng với proxy"""
    account, proxy, custom_password, index, total, prefix = args
    
    username = account["username"]
    current_password = account["password"]
    cookie = account["cookie"]
    
    try:
        # Parse proxy format: login:password@hostname:port
        if '@' not in proxy:
            log_info(f"Invalid proxy format: {proxy}")
            return False, username, "Invalid proxy format"
            
        auth_part, server_part = proxy.split('@', 1)
        if ':' not in auth_part or ':' not in server_part:
            log_info(f"Invalid proxy format: {proxy}")
            return False, username, "Invalid proxy format"
            
        proxy_username, proxy_password = auth_part.split(':', 1)
        hostname, port = server_part.split(':', 1)
        
        # Tạo proxy config
        proxy_config = {
            'http': f'http://{proxy_username}:{proxy_password}@{hostname}:{port}',
            'https': f'http://{proxy_username}:{proxy_password}@{hostname}:{port}'
        }
        
        new_password = generate_password(custom_password, prefix)
        log_info(f"Processing account: {username}")
        
        # Lần 1: Thử change password
        success, result = change_password(cookie, current_password, new_password, DEFAULT_USER_AGENT, proxy_config)
        
        # Nếu thất bại, thử lại lần 2
        if not success:
            log_info(f"Retry for {username}...")
            time.sleep(0.2)
            success, result = change_password(cookie, current_password, new_password, DEFAULT_USER_AGENT, proxy_config)
        
        if success:
            log_info(f"Password changed successfully for {username}!")
            write_log(f"Password changed successfully for {username}")
            
            save_cookie(username, new_password, result)
            return True, username, f"{username}:{new_password}:{result}"
        else:
            log_info(f"Failed to change password for {username} after retry: {result}")
            write_log(f"Failed to change password for {username} after retry: {result}")
            return False, username, result
            
    except Exception as e:
        log_info(f"Account {username} error - {str(e)}")
        write_log(f"Account {username} error - {str(e)}")
        return False, username, str(e)

def run_with_delay_mode(accounts, custom_password, prefix="TD"):
    """Chế độ delay - xử lý 5 accounts rồi chờ 30s"""
    batch_size = 5
    wait_time = 30
    successful_accounts = []
    
    log_info(f"DELAY MODE: Processing {batch_size} accounts per batch, wait {wait_time}s between batches")
    log_info(f"Total: {len(accounts)} accounts")
    print("=" * 60)
    
    # Process accounts in batches
    for i in range(0, len(accounts), batch_size):
        batch = accounts[i:i+batch_size]
        log_info(f"Processing batch {i//batch_size + 1} ({len(batch)} accounts)")
        write_log(f"Processing batch {i//batch_size + 1} ({len(batch)} accounts)")
        
        for account in batch:
            username = account["username"]
            current_password = account["password"]
            cookie = account["cookie"]
            
            log_info(f"Processing account: {username}")
            
            new_password = generate_password(custom_password, prefix)
            
            # Lần 1: Thử change password
            success, result = change_password(cookie, current_password, new_password, DEFAULT_USER_AGENT)
            
            # Nếu thất bại, thử lại lần 2
            if not success:
                log_info(f"Retry for {username}...")
                time.sleep(0.2)
                success, result = change_password(cookie, current_password, new_password, DEFAULT_USER_AGENT)
            
            if success:
                log_info(f"Password changed successfully for {username}!")
                write_log(f"Password changed successfully for {username}")
                save_cookie(username, new_password, result)
                successful_accounts.append(f"{username}:{new_password}:{result}")
            else:
                log_info(f"Failed to change password for {username} after retry: {result}")
                write_log(f"Failed to change password for {username} after retry: {result}")
        
        # If there are more accounts to process, wait before processing next batch
        if i + batch_size < len(accounts):
            log_info(f"Waiting {wait_time} seconds before next batch...")
            write_log(f"Waiting {wait_time} seconds before next batch")
            time.sleep(wait_time)
    
    return successful_accounts

def run_with_proxy_mode(accounts, proxies, custom_password, custom_threads=None, prefix="TD"):
    """Chế độ proxy đa luồng - không delay"""
    total_accounts = len(accounts)
    total_proxies = len(proxies)
    
    log_info(f"PROXY MULTITHREADED MODE: Processing {total_accounts} accounts with {total_proxies} proxies")
    log_info("Enabled: compression + anti-throttling + multithreading")
    
    # Xác định số luồng sử dụng
    if custom_threads:
        max_threads = min(custom_threads, total_accounts, total_proxies, 100)
        log_info(f"Using custom threads: {max_threads}")
    else:
        max_threads = min(15, total_accounts, total_proxies)
        if total_accounts < 5:
            max_threads = total_accounts
        elif total_proxies < 10:
            max_threads = min(total_proxies, 8)
        log_info(f"Using default threads: {max_threads}")
    
    print("=" * 60)
    
    # Chuẩn bị arguments cho threads
    thread_args = []
    for i, account in enumerate(accounts):
        proxy = proxies[i % total_proxies]
        thread_args.append((account, proxy, custom_password, i+1, total_accounts, prefix))
    
    # Chạy đa luồng
    successful_accounts = []
    failed_accounts = 0
    
    with ThreadPoolExecutor(max_workers=max_threads) as executor:
        # Submit tất cả tasks
        future_to_index = {executor.submit(process_single_account_threaded, args): args[3] for args in thread_args}
        
        # Thu thập kết quả
        for future in as_completed(future_to_index):
            index = future_to_index[future]
            try:
                success, username, result = future.result()
                if success:
                    successful_accounts.append(result)
                else:
                    failed_accounts += 1
            except Exception as e:
                log_info(f"Account {index} exception: {str(e)}")
                failed_accounts += 1
    
    print("\n" + "=" * 60)
    log_info("FINAL RESULTS:")
    log_info(f"Success: {len(successful_accounts)}/{total_accounts}")
    log_info(f"Failed: {failed_accounts}/{total_accounts}")
    log_info(f"Success rate: {(len(successful_accounts)/total_accounts)*100:.1f}%")
    
    return successful_accounts

def main():
    print("Roblox Password Changer with Proxy & Multithreading")
    print("=" * 55)
    
    # Tạo tất cả files cần thiết ngay từ đầu
    create_cookie_file()
    create_accounts_file()
    
    # Tạo file proxy ngay khi khởi động
    proxy_file = os.path.join(get_script_dir(), "proxies.txt")
    create_proxy_file_if_not_exists(proxy_file)
    
    # Hiển thị User-Agent được sử dụng
    print(f"Using User-Agent: {DEFAULT_USER_AGENT}")
    print()
    
    # Menu chọn chế độ
    print("CHỌN CHỂ ĐỘ CHẠY:")
    print("1. Chế độ DELAY - Xử lý 5 accounts mỗi lần, chờ 60s (an toàn)")
    print("2. Chế độ PROXY - Sử dụng proxy + đa luồng (nhanh)")
    print("=" * 55)
    
    mode = non_blocking_input("Nhập lựa chọn (1 hoặc 2): ", 30)
    if not mode or mode not in ["1", "2"]:
        mode = "1"
        print("Mặc định sử dụng chế độ DELAY")
    
    # Chọn password
    password_choice = non_blocking_input("Enter 1 for random password or 2 for custom password: ", 30)
    
    password_prefix = "TD"  # Default prefix
    if password_choice != "2":
        custom_password = None
        # Cho phép tùy chỉnh prefix
        prefix_input = non_blocking_input("Enter password prefix (default: TD): ", 30)
        if prefix_input and prefix_input.strip():
            password_prefix = prefix_input.strip()
        print(f"Using random password generation with prefix: {password_prefix}")
    else:
        custom_password = non_blocking_input("Enter your custom password: ", 30)
        if not custom_password:
            custom_password = None
            print("No password entered, using random password generation")
        else:
            print(f"Using custom password: {custom_password}")
    
    # Đọc accounts
    accounts = read_accounts()
    if not accounts:
        print("Cannot read accounts.txt\nMake sure accounts.txt exists in the same folder")
        write_log("Failed to read accounts.txt")
        time.sleep(5)
        return
        
    log_info(f"Found {len(accounts)} accounts to process")
    write_log(f"Starting process with {len(accounts)} accounts")
    
    successful_accounts = []
    
    if mode == "1":
        # Chế độ delay
        successful_accounts = run_with_delay_mode(accounts, custom_password, password_prefix)
        
    elif mode == "2":
        # Chế độ proxy
        proxies = read_proxies_from_file(proxy_file)
        if len(proxies) == 0:
            log_info("No proxy found in proxies.txt!")
            log_info("Please add proxies to proxies.txt and run again!")
            log_info("File proxies.txt has been created in tool folder")
            time.sleep(5)
            return
        
        # Tùy chỉnh số luồng
        log_info("THREAD SETUP:")
        log_info(f"You have {len(accounts)} accounts and {len(proxies)} proxies")
        log_info("Recommended: 1-10 threads for few accounts, 5-20 threads for many accounts")
        
        thread_choice = non_blocking_input("Nhập 1 để dùng tự động, 2 để tùy chỉnh số luồng: ", 30)
        custom_threads = None
        
        if thread_choice == "2":
            thread_input = non_blocking_input(f"Enter threads (1-100, recommended 10-{min(50, len(accounts))}): ", 30)
            if thread_input and thread_input.isdigit():
                custom_threads = int(thread_input)
                if custom_threads < 1:
                    custom_threads = 1
                    log_info("Minimum threads is 1")
                elif custom_threads > 100:
                    custom_threads = 100
                    log_info("Maximum threads is 100")
                log_info(f"Will use {custom_threads} threads")
            else:
                log_info("Invalid input, using auto mode")
        else:
            log_info("Using auto thread selection")
            
        successful_accounts = run_with_proxy_mode(accounts, proxies, custom_password, custom_threads, password_prefix)
    
    # Kết quả cuối cùng
    log_info(f"COMPLETED! Changed password successfully {len(successful_accounts)}/{len(accounts)} accounts")
    write_log(f"Completed: {len(successful_accounts)}/{len(accounts)} accounts")
    log_info("Check cookie.txt for the updated accounts")
    log_info("Check log.txt for detailed activity log")
    
    # Thông báo kết thúc và chờ 10 giây
    log_info("Program will automatically close in 10 seconds...")
    write_log("Program execution completed")
    time.sleep(10)

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        error_msg = f"An error occurred: {str(e)}"
        print(error_msg)
        write_log(error_msg)
    finally:
        input("\nPress Enter to exit...")
