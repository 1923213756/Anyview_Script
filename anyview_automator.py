
import os
import re
import getpass
import time
import json
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException, StaleElementReferenceException
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys

import yaml

# --- 配置加载 ---
def load_config(config_path="config.yaml"):
    """
    从YAML文件加载配置。
    """
    if not os.path.exists(config_path):
        print(f"错误: 找不到配置文件 {config_path}")
        print("请参考 config.yaml.example 创建您的 config.yaml")
        return None
    
    try:
        with open(config_path, 'r', encoding='utf-8') as f:
            config = yaml.safe_load(f)
        return config
    except Exception as e:
        print(f"解析配置文件失败: {e}")
        return None

# 初始化占位符，将在 main 中加载
LOGIN_URL = ""
SOLUTIONS_ROOT_DIR = ""
USERNAME = ""
SOLUTIONS_JSON_PATH = ""
PASSWORD = ""

def get_solutions_from_disk(root_dir):
    """
    遍历指定目录，从README.md文件中解析出题目ID和源代码。

    Args:
        root_dir (str): 包含各章节答案的根目录。

    Returns:
        list: 一个包含字典的列表，每个字典代表一个解法，
              格式为 {'id': '题目ID', 'code': '源代码'}。
    """
    solutions = []
    # 正则表达式，用于从H2标题和代码块中提取题目ID和代码
    # 匹配 "## ... <a name='...'></a>DCXXXXXX ... ```c ... ```"
    pattern = re.compile(r"##\s*.*?<a name='.*?'></a>(DC\w+).*?```(?:c|cpp|java)\n(.*?)\n```", re.DOTALL | re.IGNORECASE)

    for chapter_dir in sorted(os.listdir(root_dir)):
        chapter_path = os.path.join(root_dir, chapter_dir)
        if os.path.isdir(chapter_path) and chapter_dir.startswith("chapter"):
            readme_path = os.path.join(chapter_path, "README.md")
            if os.path.exists(readme_path):
                with open(readme_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    # 查找所有匹配项，因为一个文件可能包含多个题目
                    matches = pattern.findall(content)
                    for match in matches:
                        problem_id = match[0].strip()
                        code = match[1].strip()
                        # 添加必需的头文件引用
                        header = '#include "allinclude.h"  //DO NOT edit this line\n'
                        if problem_id and code:
                            if header not in code:
                                code = header + code
                            solutions.append({"id": problem_id, "code": code})
                            print(f"找到题目: {problem_id} (位于 {chapter_dir})")
    
    # 按题目ID的字母顺序排序
    solutions.sort(key=lambda x: x['id'])
    return solutions

def save_solutions_to_json(solutions, filepath):
    """
    将题目答案保存到JSON文件中。
    """
    try:
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(solutions, f, ensure_ascii=False, indent=4)
        print(f"成功保存 {len(solutions)} 个题目答案到 {filepath}")
    except Exception as e:
        print(f"保存JSON文件失败: {e}")

def load_solutions_from_json(filepath):
    """
    从JSON文件中读取题目答案。
    """
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            solutions = json.load(f)
        print(f"成功从 {filepath} 加载 {len(solutions)} 个题目答案")
        return solutions
    except Exception as e:
        print(f"读取JSON文件失败: {e}")
        return None

def login(driver, username, password):
    """
    使用提供的凭据登录AnyView。

    Args:
        driver: Selenium WebDriver实例。
        username (str): 用户名/学号。
        password (str): 密码。

    Returns:
        bool: 登录成功返回True，否则返回False。
    """
    print("正在尝试登录...")
    try:
        driver.get(LOGIN_URL)
        # 等待用户名输入框加载完成
        user_input = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'input[placeholder="请输入账号"]'))
        )
        # 输入用户名和密码
        user_input.send_keys(username)
        password_input = driver.find_element(By.CSS_SELECTOR, 'input[placeholder="请输入密码"]')
        password_input.send_keys(password)

        # 尝试选择学校 (广东工业大学)
        try:
            school_input = driver.find_element(By.CSS_SELECTOR, 'input[placeholder="请选择您的学校"]')
            school_input.click()
            import time
            time.sleep(1) # 等待动画
            # 找到包含“广东工业大学”的选项
            gdut_option = WebDriverWait(driver, 5).until(
                EC.element_to_be_clickable((By.XPATH, "//li[contains(., '广东工业大学')]"))
            )
            gdut_option.click()
            print("已选择学校: 广东工业大学")
        except Exception as e:
            print("跳过学校选择 (可能已默认选中或结构不符)")

        # 点击登录按钮
        login_btn = driver.find_element(By.CSS_SELECTOR, "button.loginForm-item-loginButton")
        login_btn.click()

        # 等待登录成功后的页面元素出现
        # 登录后通常会跳转，等待 URL 包含 dashboard 或 exercises
        WebDriverWait(driver, 15).until(
            lambda d: "/exercises" in d.current_url or "/dashboard" in d.current_url or d.find_elements(By.XPATH, "//span[contains(text(), '题目集')]")
        )
        print("登录成功！")
        return True
    except TimeoutException:
        print("登录失败！页面响应超时或未能找到登录成功后的标志。")
        return False
    except Exception as e:
        print(f"登录过程中发生错误: {e}")
        return False

def submit_solution(driver, solution):
    """
    导航到指定题目页面，粘贴并提交代码。

    Args:
        driver: Selenium WebDriver实例。
        solution (dict): 包含 'id' 和 'code' 的字典。
    """
    problem_id = solution['id']
    code = solution['code']
    print(f"\n--- 开始处理题目: {problem_id} ---")

    try:
        # 0. 移除会产生高频请求的 driver.title 检查，改为在发生异常时才捕获
        
        # 1. 处理课程选择 (Dashboard)
        # 1. 处理课程选择 (Dashboard)
        if "/exercises/problems" not in driver.current_url and "/exercises/coding" not in driver.current_url:
            print("当前在课程选择页面，等待应用加载就绪...")
            try:
                # 关键：确保用户头像加载出来，这通常意味着 Dashboard 状态已稳定
                WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, ".el-avatar"))
                )
                time.sleep(2) # 稳定时间，跳过 skeleton 状态
                
                # 特别针对：数据结构(C语言版)
                # 使用标题文字定位更稳定
                course_title_xpath = "//span[contains(text(), '数据结构')]"
                course_btn = WebDriverWait(driver, 10).until(
                    EC.presence_of_element_located((By.XPATH, course_title_xpath))
                )
                
                # 使用 JS 点击
                driver.execute_script("arguments[0].click();", course_btn)
                print("已点击课程标题进入...")
                
                # 等待 URL 变更
                WebDriverWait(driver, 15).until(lambda d: "/exercises/problems" in d.current_url)
                time.sleep(2) # 等待列表内容加载
                
                # 检查是否有 [400] 错误消息 (Element Plus Error Toast)
                error_toasts = driver.find_elements(By.CLASS_NAME, "el-message--error")
                if error_toasts or "No Data" in driver.page_source:
                    print("检测到加载失败或 400 错误，执行刷新修复...")
                    driver.refresh()
                    time.sleep(3)
            except Exception as e:
                print(f"进入课程时发生异常: {e}")
                if "/exercises/problems" not in driver.current_url:
                    driver.get("https://anyview.gdut.edu.cn/student/exercises/problems")

        # 2. 在题目列表中寻找题目
        print(f"正在列表中寻找题目 {problem_id}...")
        
        # 等待加载动画消失
        try:
            WebDriverWait(driver, 10).until_not(
                EC.presence_of_element_located((By.CLASS_NAME, "el-loading-mask"))
            )
        except: pass

        # 根据最新调研，章节按钮类名为 .chapter-btn
        try:
            chapters = WebDriverWait(driver, 10).until(
                EC.presence_of_all_elements_located((By.CSS_SELECTOR, "div.chapter-btn"))
            )
        except:
            chapters = driver.find_elements(By.CSS_SELECTOR, ".el-tabs__item") # Fallback

        found = False
        for i in range(len(chapters)):
            # 重新获取以防失效
            current_chapters = driver.find_elements(By.CSS_SELECTOR, "div.chapter-btn")
            if not current_chapters:
                current_chapters = driver.find_elements(By.CSS_SELECTOR, ".el-tabs__item")
            
            if i >= len(current_chapters): break
            chapter = current_chapters[i]
            
            chapter_name = chapter.text.strip()
            # 排除掉奇怪的空内容或非章节内容
            if not chapter_name or len(chapter_name) > 15:
                continue

            print(f"进入章节: {chapter_name}")
            driver.execute_script("arguments[0].click();", chapter)
            
            # 等待列表刷新
            time.sleep(2) 
            try:
                # 等待加载遮罩消失
                WebDriverWait(driver, 5).until_not(
                    EC.presence_of_element_located((By.CLASS_NAME, "el-loading-mask"))
                )
            except: pass
            
            # 搜索题目：AnyView 现在使用 questions-item-name 存储 ID
            try:
                # 寻找具体的题目 ID 跨度
                xpath_expr = f"//span[contains(@class, 'questions-item-name') and contains(text(), '{problem_id}')]"
                
                problem_item = WebDriverWait(driver, 2).until(
                    EC.presence_of_element_located((By.XPATH, xpath_expr))
                )
                
                print(f"成功找到题目行: {problem_item.text.strip()}")

                # Check if passed BEFORE clicking
                try:
                    # Find the parent row (tr)
                    row = problem_item.find_element(By.XPATH, "./ancestor::tr")
                    if "已通过" in row.text:
                        print(f"题目 {problem_id} 已通过，跳过。")
                        found = True
                        return # Skip the rest of this function for this problem
                except Exception as e:
                    print(f"检查题目状态时出错: {e}，继续尝试提交")
                
                # 滚动到中心并点击
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", problem_item)
                time.sleep(0.5)
                # 点击该元素（通常包含点击事件）
                driver.execute_script("arguments[0].click();", problem_item)
                found = True
                break
            except:
                # 如果没找到，尝试在整个表格内模糊匹配
                try:
                    xpath_fuzzy = f"//tr[contains(@class, 'el-table__row')]//div[contains(text(), '{problem_id}')]"
                    problem_item = driver.find_element(By.XPATH, xpath_fuzzy)
                    print(f"通过模糊匹配找到题目: {problem_id}")
                    
                    # Check if passed BEFORE clicking
                    try:
                        # Find the parent row (tr)
                        row = problem_item.find_element(By.XPATH, "./ancestor::tr")
                        if "已通过" in row.text:
                            print(f"题目 {problem_id} 已通过，跳过。")
                            found = True
                            return # Skip the rest of this function for this problem
                    except Exception as e:
                        print(f"检查题目状态时出错: {e}，继续尝试提交")

                    driver.execute_script("arguments[0].click();", problem_item)
                    found = True
                    break
                except:
                    continue
        
        if not found:
            print(f"在所有已显示章节中均未找到题目 {problem_id}")
            return

        # 3. 在编辑器中粘贴代码
        print("正在等待编辑器渲染...")
        focus_target = None
        
        # Retry logic for editor rendering
        max_retries = 3
        for attempt in range(max_retries):
            try:
                # 修改策略：点击可视化的代码行区域 (.view-lines) 而不是隐藏的 textarea
                # 这可以避免点击到行号区域
                focus_target = WebDriverWait(driver, 15).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, ".monaco-editor .view-lines"))
                )
                print("编辑器代码区域已定位")
                time.sleep(1)
                break # Success
            except:
                print(f"定位代码区域失败 (尝试 {attempt+1}/{max_retries})...")
                if attempt < max_retries - 1:
                    print("刷新页面重试...")
                    driver.refresh()
                    time.sleep(5)
                else:
                    print("严重错误：无法聚焦编辑器，已达到最大重试次数")
                    driver.get("https://anyview.gdut.edu.cn/student/exercises/problems")
                    return

        # 使用 ActionChains 模拟真实键盘输入
        # 这种方式最模拟人类，兼容性最好
        print("正在通过键盘模拟输入代码...")
        try:
            actions = ActionChains(driver)
            
            # 1. 聚焦元素 (点击代码行区域中心)
            if focus_target:
                actions.move_to_element(focus_target).click().perform()
                time.sleep(0.5)
            
            # 重置 action 用于后续输入
            actions = ActionChains(driver)
            # 策略：多次尝试不同组合的 "全选+删除"，确保清空
            
            # 尝试 1: Mac 风格 (Command + A -> Delete)
            actions = ActionChains(driver)
            actions.key_down(Keys.COMMAND).send_keys('a').key_up(Keys.COMMAND)
            actions.pause(0.2)
            actions.send_keys(Keys.DELETE)
            actions.send_keys(Keys.BACK_SPACE)
            actions.perform()
            time.sleep(0.5)

            # 尝试 2: Windows 风格 (Control + A -> Delete)
            actions = ActionChains(driver)
            actions.key_down(Keys.CONTROL).send_keys('a').key_up(Keys.CONTROL)
            actions.pause(0.2)
            actions.send_keys(Keys.DELETE)
            actions.send_keys(Keys.BACK_SPACE)
            actions.perform()
            time.sleep(0.5)
            
            # 重置 Actions 用于输入
            actions = ActionChains(driver)
            
            # 3. 输入新代码
            # 分块输入防止过长卡顿
            chunk_size = 500
            for i in range(0, len(code), chunk_size):
                actions.send_keys(code[i:i+chunk_size])
                
            actions.perform()
            print("代码输入完成")
            time.sleep(1) # 等待输入生效
            
        except Exception as e:
            print(f"键盘输入模拟失败: {e}")
            driver.get("https://anyview.gdut.edu.cn/student/exercises/problems")
            return

        # 4. 点击运行/提交按钮
        print("查找运行按钮 (icon-chengzuyunxing)...")
        try:
            # 网站使用 iconfont，图标类名 icon-chengzuyunxing 代表运行
            # 移除 .icon-bianyi (编译)，确保点击的是运行
            run_btn = WebDriverWait(driver, 10).until(
                EC.element_to_be_clickable((By.CSS_SELECTOR, ".icon-chengzuyunxing, button.run-btn"))
            )
            # 点击两次，以防第一次无效
            run_btn.click()
            time.sleep(1)
            run_btn.click()
            print("已点击运行按钮 (2次)")
        except TimeoutException:
            print("未找到运行图标，尝试查找包含'运行'文字的按钮...")
            try:
                # 尝试更宽泛的搜索，包括 span 文本
                run_btn = driver.find_element(By.XPATH, "//button[contains(., '运行')] | //span[contains(., '运行')]/..")
                run_btn.click()
                time.sleep(1)
                run_btn.click()
                print("已点击包含'运行'文字的按钮 (2次)")
            except:
                print("未找到运行按钮")

        # 5. 等待并反馈结果
        print("等待结果反馈 (15秒)...")
        time.sleep(15)
        
        # 6. 返回题目列表 (强制跳转，最稳妥)
        print("正在强制跳转回题目列表...")
        driver.get("https://anyview.gdut.edu.cn/student/exercises/problems")
        time.sleep(2)
        # 确保回到了列表页
        try:
            WebDriverWait(driver, 10).until(lambda d: "/exercises/problems" in d.current_url)
        except: pass

    except WebDriverException as e:
        print(f"致命错误: 浏览器连接中断 ({e})。停止处理。")
        raise # 向上抛出以在 main 中停止循环
    except Exception as e:
        print(f"处理题目 {problem_id} 时发生异常: {e}")

def main():
    """
    主函数，协调整个自动化流程。
    """
    # 0. 加载配置
    config = load_config()
    if not config:
        return

    global LOGIN_URL, SOLUTIONS_ROOT_DIR, USERNAME, SOLUTIONS_JSON_PATH, PASSWORD
    LOGIN_URL = config.get('settings', {}).get('login_url', "https://anyview.gdut.edu.cn/student/")
    SOLUTIONS_ROOT_DIR = config.get('settings', {}).get('solutions_root_dir', "gdut_anyview_example-main")
    SOLUTIONS_JSON_PATH = config.get('settings', {}).get('solutions_json_path', "solutions.json")
    USERNAME = config.get('credentials', {}).get('username', "")
    PASSWORD = config.get('credentials', {}).get('password', "")

    if not USERNAME or not PASSWORD:
        print("错误: 配置文件中缺少用户名或密码")
        return

    # 1. 尝试从JSON加载或重新扫描
    solutions = []
    if os.path.exists(SOLUTIONS_JSON_PATH):
        print(f"检测到 {SOLUTIONS_JSON_PATH} 存在。")
        choice = input("是否直接从JSON加载答案？(y/n, 默认y): ").strip().lower()
        if choice != 'n':
            solutions = load_solutions_from_json(SOLUTIONS_JSON_PATH)
    
    if not solutions:
        print("正在从磁盘扫描题目答案...")
        solutions = get_solutions_from_disk(SOLUTIONS_ROOT_DIR)
        if solutions:
            save_solutions_to_json(solutions, SOLUTIONS_JSON_PATH)

    if not solutions:
        print("错误：未找到任何有效的题目答案。请检查目录和文件格式。" )
        return

    print(f"\n准备处理 {len(solutions)} 个题目的答案。")

    # 2. 凭据已从配置加载
    password = PASSWORD

    # 3. 初始化WebDriver
    #
    # *** 重要 ***
    # 请确保你已经下载了chromedriver并将其路径配置好
    # 如果chromedriver在你的系统PATH中，直接调用webdriver.Chrome()即可
    # 否则，你需要指定路径，例如:
    # driver = webdriver.Chrome(executable_path='/path/to/your/chromedriver')
    try:
        driver = webdriver.Chrome()
        driver.implicitly_wait(5) # 设置一个隐式等待
    except Exception as e:
        print(f"无法初始化Chrome WebDriver: {e}")
        print("请确保您已正确安装Chrome浏览器和匹配的ChromeDriver，并将其添加到了系统PATH中。")
        return

    try:
        # 4. 登录
        if not login(driver, USERNAME, password):
            return # 登录失败则退出

        # 5. 遍历并提交所有答案
        try:
            for solution in solutions:
                submit_solution(driver, solution)
                # 在每个题目提交后多等一会儿，防止过快导致崩溃
                import time
                time.sleep(2)
        except WebDriverException:
            print("\n检测到浏览器已关闭或连接丢失，退出流程。")

        print("\n所有题目处理完毕！")

    finally:
        # 6. 关闭浏览器
        input("按Enter键关闭浏览器...")
        driver.quit()

if __name__ == "__main__":
    main()
