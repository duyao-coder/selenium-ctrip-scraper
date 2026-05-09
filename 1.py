import os
import time
import random
import requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.common.exceptions import TimeoutException, NoSuchElementException


# ============================================================================
# 目标URL配置
# ============================================================================
TARGET_URL = (
    "https://vacations.ctrip.com/travel/detail/p3566821/"
    "?city=2&ctm_ref=vactang_scene_40000019"
    "#ctm_ref=hp_group_pt_pro_01"
)

# ============================================================================
# 输出配置
# ============================================================================
OUTPUT_DIR = "images"
TARGET_REVIEW_INDEX = 9  # 第10个评论项，索引从0开始

# ============================================================================
# Edge浏览器驱动路径配置
# ============================================================================
EDGE_DRIVER_PATH = r"D:\webdriver\edgedriver_win64 (1)\msedgedriver.exe"

# ============================================================================
# User-Agent轮换池（降低被识别为爬虫的概率）
# ============================================================================
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36 Edg/119.0.0.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.2 Safari/605.1.15",
]

# ============================================================================
# 反爬与延迟配置
# ============================================================================
# 图片下载间隔随机范围（秒），降低并发、避免IP被封
DOWNLOAD_DELAY_RANGE = (3, 8)

# 页面加载后额外等待时间（秒），确保JS渲染完成
RENDER_WAIT = 5

# Edge浏览器启动参数
EDGE_OPTIONS_ARGS = [
    "--headless=new",
    "--disable-gpu",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--window-size=1920,1080",
    "--disable-blink-features=AutomationControlled",
]

# 等待评论加载的最大重试次数与间隔
MAX_LOAD_RETRIES = 5
LOAD_RETRY_DELAY = 2


def get_random_user_agent() -> str:
    """
    从User-Agent池中随机选取一个

    Returns:
        str: 随机User-Agent字符串
    """
    return random.choice(USER_AGENTS)


def init_driver():
    """
    初始化Edge浏览器驱动并配置反爬参数

    Returns:
        webdriver.Edge: 配置好的Edge驱动实例
    """
    options = webdriver.EdgeOptions()
    for arg in EDGE_OPTIONS_ARGS:
        options.add_argument(arg)

    ua = get_random_user_agent()
    options.add_argument(f"--user-agent={ua}")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)

    service = EdgeService(executable_path=EDGE_DRIVER_PATH)
    driver = webdriver.Edge(service=service, options=options)
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    })
    return driver


def download_image(url: str, filepath: str) -> bool:
    """
    下载单张图片到本地（使用随机User-Agent）

    Args:
        url (str): 图片网络地址
        filepath (str): 本地保存路径

    Returns:
        bool: 下载是否成功
    """
    try:
        headers = {
            "User-Agent": get_random_user_agent(),
            "Referer": "https://vacations.ctrip.com/"
        }
        response = requests.get(url, headers=headers, timeout=15)
        if response.status_code == 200:
            with open(filepath, "wb") as f:
                f.write(response.content)
            return True
        return False
    except Exception:
        return False


def ensure_reviews_loaded(driver, min_count: int) -> list:
    """
    等待并确保评论区至少加载了指定数量的评论项

    通过显式等待 + 滚动触发懒加载 + 点击"查看更多"按钮的组合策略，
    确保目标评论已经渲染到DOM中。

    Args:
        driver (webdriver.Edge): 浏览器驱动实例
        min_count (int): 至少需要加载的评论数量

    Returns:
        list: 已加载的评论元素列表

    Raises:
        TimeoutException: 在最大重试次数内仍无法加载足够评论
    """
    wait = WebDriverWait(driver, 20)

    # 1. 等待评论区容器本身出现在DOM中
    review_container = wait.until(
        EC.presence_of_element_located((By.ID, "js_Review"))
    )

    # 2. 滚动到评论区，触发懒加载
    driver.execute_script("arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});", review_container)
    time.sleep(2)

    # 3. 循环等待，直到评论数量达标或达到最大重试次数
    for attempt in range(1, MAX_LOAD_RETRIES + 1):
        # 再次滚动到页面底部，触发可能的无限滚动加载
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(LOAD_RETRY_DELAY)

        # 尝试点击"查看更多"按钮（如果存在）
        try:
            load_more = driver.find_element(
                By.XPATH,
                "//*[@id='js_Review']//a[contains(text(), '查看更多') or contains(text(), '加载更多')]"
            )
            if load_more.is_displayed():
                driver.execute_script("arguments[0].click();", load_more)
                print(f"  -> 点击了'查看更多'按钮，等待加载...")
                time.sleep(LOAD_RETRY_DELAY)
        except NoSuchElementException:
            pass

        # 获取当前已加载的评论项
        review_items = review_container.find_elements(By.CLASS_NAME, "ct-review-list-item")
        print(f"  -> 第 {attempt} 次检查，已加载 {len(review_items)} 条评论")

        if len(review_items) >= min_count:
            return review_items

    raise TimeoutException(
        f"在 {MAX_LOAD_RETRIES} 次尝试后，评论仅加载了 {len(review_items)} 条，"
        f"未达到要求的 {min_count} 条"
    )


def main():
    """
    主函数：抓取携程详情页第10条评论下指定类别的所有图片
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    driver = init_driver()

    try:
        print("正在打开目标页面...")
        driver.get(TARGET_URL)

        # 等待评论加载（至少加载到第10条）
        print("正在等待评论区加载...")
        review_items = ensure_reviews_loaded(driver, TARGET_REVIEW_INDEX + 1)
        print(f"评论加载完成，共找到 {len(review_items)} 条评论")

        target_item = review_items[TARGET_REVIEW_INDEX]

        # 滚动到目标评论项，确保其内部元素已渲染
        driver.execute_script(
            "arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});",
            target_item
        )
        time.sleep(2)

        # 在当前评论项中查找 class 包含 ct-review-evaluation-mai 的元素
        try:
            eval_elem = target_item.find_element(
                By.CSS_SELECTOR, "[class*='ct-review-evaluation-mai']"
            )
        except NoSuchElementException:
            print("未在当前评论项中找到 class 包含 'ct-review-evaluation-mai' 的元素")
            return

        # 获取该元素下所有 ct-review-photo-item（同级图片）
        photo_items = eval_elem.find_elements(By.CLASS_NAME, "ct-review-photo-item")

        if not photo_items:
            print("未找到任何图片项")
            return

        print(f"共找到 {len(photo_items)} 张图片，开始下载...")

        saved_count = 0
        for idx, photo in enumerate(photo_items, 1):
            try:
                img = photo.find_element(By.TAG_NAME, "img")
                src = img.get_attribute("src")

                # 部分页面使用懒加载，真实地址在 data-src
                if not src:
                    src = img.get_attribute("data-src")

                if not src:
                    print(f"第 {idx} 张图片缺少 src 属性，跳过")
                    continue

                ext = os.path.splitext(src.split("?")[0])[1] or ".jpg"
                filename = os.path.join(OUTPUT_DIR, f"review_10_img_{idx}{ext}")

                if download_image(src, filename):
                    print(f"已保存: {filename} <- {src}")
                    saved_count += 1
                else:
                    print(f"下载失败: {src}")
            except Exception as e:
                print(f"处理第 {idx} 张图片时出错: {e}")

            # 每张图片下载后随机延迟，降低并发、避免IP被封
            if idx < len(photo_items):
                delay = random.uniform(*DOWNLOAD_DELAY_RANGE)
                print(f"  -> 等待 {delay:.1f} 秒后继续...")
                time.sleep(delay)

        print(f"任务完成，成功下载 {saved_count}/{len(photo_items)} 张图片")

    except TimeoutException as e:
        print(f"等待超时: {e}")
    except Exception as e:
        print(f"运行过程中发生错误: {e}")
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
