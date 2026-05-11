import os
import sys
import re
import time
import random
import hashlib
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

from loguru import logger
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium_stealth import stealth
from webdriver_manager.microsoft import EdgeChromiumDriverManager
from requests.exceptions import RequestException, Timeout, ConnectionError


# ============================================================================
# 日志配置
# ============================================================================
logger.remove()
logger.add(
    sys.stdout,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
    level="INFO"
)
logger.add(
    "logs/spider_{time:YYYY-MM-DD}.log",
    rotation="00:00",
    retention="7 days",
    encoding="utf-8",
    level="DEBUG"
)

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
REVIEWS_OUTPUT_FILE = "reviews.json"
TARGET_REVIEW_INDEX = 9  # 第10个评论项，索引从0开始
MAX_REVIEWS_TO_SCRAPE = 10  # 爬取评论数量上限

# ============================================================================
# 翻页配置
# ============================================================================
# 爬取的目标页码范围（从第5页到第6页，每页前10条）
TARGET_PAGE_START = 5  # 起始页码
TARGET_PAGE_END = 6  # 结束页码
MAX_REVIEWS_PER_PAGE = 10  # 每页爬取评论数

# 图片下载配置
DOWNLOAD_IMAGES = True  # 是否下载图片
IMAGE_DOWNLOAD_REVIEW_INDEX = 10  # 只下载第N条评论的图片（0=全部）
# ============================================================================
# 爬取的目标页码范围（从第5页到第6页，每页前10条）
TARGET_PAGE_START = 5  # 起始页码
TARGET_PAGE_END = 6  # 结束页码
MAX_REVIEWS_PER_PAGE = 10  # 每页爬取评论数

# ============================================================================
# 浏览器启动参数配置
# ============================================================================
EDGE_OPTIONS_ARGS = [
    "--headless=new",
    "--disable-gpu",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--window-size=1920,1080",
    "--disable-blink-features=AutomationControlled",
]

# ============================================================================
# Edge浏览器驱动本地回退路径配置
# ============================================================================
# 当 webdriver-manager 因网络问题无法自动下载时，使用此本地路径
EDGE_DRIVER_FALLBACK_PATH = r"D:\webdriver\edgedriver_win64 (1)\msedgedriver.exe"

# ============================================================================
# 反爬与延迟配置
# ============================================================================
# 图片下载间隔随机范围（秒），降低并发、避免IP被封
DOWNLOAD_DELAY_RANGE = (3, 8)

# 页面加载后额外等待时间（秒），确保JS渲染完成
RENDER_WAIT = 5

# 等待评论加载的最大重试次数与间隔
MAX_LOAD_RETRIES = 5
LOAD_RETRY_DELAY = 2

# 并发下载的最大线程数（建议不超过5，避免触发反爬）
MAX_DOWNLOAD_WORKERS = 3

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
# 页面选择器配置（便于快速适配页面改版）
# ============================================================================
SELECTORS = {
    "review_container": "#js_Review",
    "review_item": ".ct-review-list-item",
    "load_more_buttons": [
        "//a[contains(text(), '查看更多')]",
        "//a[contains(text(), '加载更多')]",
        "//button[contains(text(), '查看更多')]",
        "//span[contains(text(), '展开更多')]/parent::*",
    ],
    # 分页器按钮选择器（XPath格式，{page} 会被替换为实际页码）
    "page_button_xpath": [
        "//ul[contains(@class, 'pagination')]//a[contains(text(), '{page}')]",
        "//li[contains(@class, 'pagination')]//a[contains(text(), '{page}')]",
        "//ul[contains(@class, 'pagination')]//li[contains(@class, '{page}')]//a",
        "//div[contains(@class, 'pagination')]//a[contains(text(), '{page}')]",
        "//li[contains(@class, 'ant-pagination-item')]//a[text()='{page}']",
        "//li[contains(@class, 'number')]//a[text()='{page}']",
        "//a[contains(@class, 'page') and text()='{page}']",
        "//span[contains(@class, 'page') and text()='{page}']",
    ],
    # 下一页按钮选择器（翻页备选方案）
    "next_page_button_xpath": [
        "//a[contains(@class, 'next')]",
        "//a[contains(text(), '下一页')]",
        "//li[contains(@class, 'next')]//a",
        "//button[contains(@class, 'next')]",
    ],
    "target_category": "[class*='ct-review-evaluation-mai']",
    "photo_item": ".ct-review-photo-item",
    # 评论字段解析（基于实际页面结构，按优先级列出备选选择器）
    "review_user_name": [
        ".ct-review-person-name",
        "[data-testid*='user_info_name']",
        ".user-name",
        ".name",
    ],
    "review_rating": [
        ".ct-review-top-score-main .ct-review-text-1",
        "[data-testid*='score_box'] .ct-review-text-1",
        ".ct-review-top-score",
        "[class*='star']",
    ],
    "review_content": [
        ".ct-review-evaluation-detail",
        "[data-testid*='main_content_text']",
        ".review-content",
        ".comment",
        "[class*='content']",
    ],
    "review_time": [
        ".ct-review-top-score-extra .ct-review-text-4",
        "[data-testid*='ipAttributionName']",
        ".ct-review-text-4",
        "[class*='time']",
        "[class*='date']",
    ],
    "review_useful_count": [
        ".ct-review-helpful-text",
        "[data-testid*='zan_num']",
        ".useful",
        ".like",
    ],
    "review_photo_img": [
        ".ct-review-photo-item img",
        "[data-testid*='attach_img'] img",
        "[class*='photo'] img",
    ],
}


# ============================================================================
# 工具函数
# ============================================================================
def get_random_user_agent() -> str:
    """
    从User-Agent池中随机选取一个

    Returns:
        str: 随机User-Agent字符串
    """
    return random.choice(USER_AGENTS)


def get_image_hash(url: str) -> str:
    """
    基于URL生成唯一标识，用于去重

    Args:
        url (str): 图片URL

    Returns:
        str: MD5哈希前8位
    """
    return hashlib.md5(url.encode()).hexdigest()[:8]


def is_valid_image(filepath: str) -> bool:
    """
    校验文件是否为有效图片（通过magic number）

    Args:
        filepath (str): 文件路径

    Returns:
        bool: 是否为有效图片
    """
    image_signatures = {
        b'\xff\xd8\xff': 'jpg',
        b'\x89PNG\r\n\x1a\n': 'png',
        b'GIF87a': 'gif',
        b'GIF89a': 'gif',
        b'BM': 'bmp',
    }
    try:
        with open(filepath, 'rb') as f:
            header = f.read(16)
        for sig in image_signatures:
            if header.startswith(sig):
                return True
        return False
    except Exception:
        return False


# ============================================================================
# 评论解析相关函数
# ============================================================================
def find_element_text_by_priority(parent, selectors: list) -> str:
    """
    按优先级尝试多个选择器，获取首个匹配元素的文本内容

    Args:
        parent: Selenium 元素对象
        selectors (list): CSS 选择器列表（按优先级排序）

    Returns:
        str: 匹配到的文本内容，未找到则返回空字符串
    """
    for selector in selectors:
        try:
            elem = parent.find_element(By.CSS_SELECTOR, selector)
            text = elem.text.strip()
            if text:
                return text
        except NoSuchElementException:
            continue
    return ""


def extract_rating_from_element(elem) -> float:
    """
    从评分元素中提取评分数值

    支持从文本内容（如 "4.3"、"5分"）或 class 名（如 star5）中提取。
    携程页面评分通常是文本形式的数字（如 4.3/5）。

    Args:
        elem: Selenium 元素对象

    Returns:
        float: 评分数值（0-5），无法解析则返回 0.0
    """
    if elem is None:
        return 0.0
    
    # 优先从文本内容提取（如 "4.3"、"4.3/5"、"5分"）
    text = elem.text.strip()
    if text:
        match = re.search(r'(\d+(?:\.\d+)?)', text)
        if match:
            try:
                val = float(match.group(1))
                return val if 0 <= val <= 5 else 0.0
            except ValueError:
                pass
    
    # 尝试从 class 名提取（如 "star5"、"star-5"）
    class_attr = elem.get_attribute("class") or ""
    for part in class_attr.replace("-", "").replace("_", "").split():
        if part.startswith("star") and len(part) > 4:
            try:
                return float(part[4:])
            except ValueError:
                pass
    
    return 0.0


def parse_review_item(review_elem, index: int) -> dict:
    """
    解析单条评论元素，提取所有目标字段

    Args:
        review_elem: 单条评论的 Selenium 元素对象
        index (int): 评论序号（从 1 开始）

    Returns:
        dict: 包含评论各字段的字典
    """
    review_data = {
        "index": index,
        "user_name": "",
        "rating": 0,
        "content": "",
        "publish_time": "",
        "useful_count": 0,
        "image_urls": [],
    }

    # 1. 用户名
    review_data["user_name"] = find_element_text_by_priority(
        review_elem, SELECTORS["review_user_name"]
    )

    # 2. 评分（需单独提取数值）
    rating_elem = None
    for selector in SELECTORS["review_rating"]:
        try:
            rating_elem = review_elem.find_element(By.CSS_SELECTOR, selector)
            break
        except NoSuchElementException:
            continue
    review_data["rating"] = extract_rating_from_element(rating_elem)

    # 3. 评论内容
    review_data["content"] = find_element_text_by_priority(
        review_elem, SELECTORS["review_content"]
    )

    # 4. 评论时间
    review_data["publish_time"] = find_element_text_by_priority(
        review_elem, SELECTORS["review_time"]
    )

    # 5. 点赞/有用数（尝试提取数字）
    useful_text = find_element_text_by_priority(
        review_elem, SELECTORS["review_useful_count"]
    )
    if useful_text:
        import re
        match = re.search(r'(\d+)', useful_text)
        if match:
            review_data["useful_count"] = int(match.group(1))

    # 6. 图片链接列表
    image_urls = []
    for selector in SELECTORS["review_photo_img"]:
        try:
            img_elems = review_elem.find_elements(By.CSS_SELECTOR, selector)
            for img in img_elems:
                src = img.get_attribute("src") or img.get_attribute("data-src")
                if src and src not in image_urls:
                    image_urls.append(src)
            if image_urls:
                break
        except Exception:
            continue
    review_data["image_urls"] = image_urls

    return review_data


def save_reviews_to_json(reviews: list, filepath: str) -> bool:
    """
    将评论数据保存为 JSON 文件

    Args:
        reviews (list): 评论字典列表
        filepath (str): 输出文件路径

    Returns:
        bool: 保存是否成功
    """
    import json
    
    try:
        output_data = {
            "source_url": TARGET_URL,
            "scraped_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_count": len(reviews),
            "reviews": reviews,
        }
        
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(output_data, f, ensure_ascii=False, indent=2)
        
        logger.success("评论数据已保存到: {}", filepath)
        return True
    except Exception as e:
        logger.error("保存 JSON 文件失败: {}", e)
        return False


# ============================================================================
# WebDriver 初始化
# ============================================================================
def init_driver():
    """
    初始化Edge浏览器驱动并配置反爬参数

    使用 webdriver-manager 自动管理驱动版本，
    配合 selenium-stealth 进行深度指纹伪装。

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

    # 使用 webdriver-manager 自动下载并匹配驱动版本
    # 若网络不可用，回退到本地驱动路径
    try:
        service = EdgeService(EdgeChromiumDriverManager().install())
    except Exception as e:
        logger.warning("webdriver-manager 自动下载失败: {}，尝试使用本地驱动...", e)
        if os.path.exists(EDGE_DRIVER_FALLBACK_PATH):
            service = EdgeService(executable_path=EDGE_DRIVER_FALLBACK_PATH)
        else:
            logger.error("本地驱动路径不存在: {}", EDGE_DRIVER_FALLBACK_PATH)
            raise
    
    driver = webdriver.Edge(service=service, options=options)

    # 隐藏 navigator.webdriver 属性
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
    })

    # 使用 selenium-stealth 进行深度指纹伪装（仅 Chrome 支持，Edge 会跳过）
    try:
        stealth(
            driver,
            languages=["zh-CN", "zh"],
            vendor="Google Inc.",
            platform="Win32",
            webgl_vendor="Intel Inc.",
            renderer="Intel Iris OpenGL Engine",
            fix_hairline=True,
        )
    except ValueError as e:
        logger.warning("selenium-stealth 不支持当前浏览器: {}，跳过深度伪装", e)

    return driver


# ============================================================================
# 页面交互与元素加载
# ============================================================================
def click_load_more(driver) -> bool:
    """
    尝试多种策略点击"加载更多"按钮

    Args:
        driver (webdriver.Edge): 浏览器驱动实例

    Returns:
        bool: 是否成功点击
    """
    for xpath in SELECTORS["load_more_buttons"]:
        try:
            btn = driver.find_element(By.XPATH, xpath)
            if btn.is_displayed():
                driver.execute_script("arguments[0].click();", btn)
                logger.info("点击了'加载更多'按钮: {}", xpath)
                return True
        except NoSuchElementException:
            continue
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
        EC.presence_of_element_located((By.CSS_SELECTOR, SELECTORS["review_container"]))
    )
    logger.info("评论区容器已加载")

    # 2. 滚动到评论区，触发懒加载
    driver.execute_script(
        "arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});",
        review_container
    )
    time.sleep(1)  # 短暂等待滚动动画完成

    # 3. 循环等待，直到评论数量达标或达到最大重试次数
    for attempt in range(1, MAX_LOAD_RETRIES + 1):
        # 再次滚动到页面底部，触发可能的无限滚动加载
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(LOAD_RETRY_DELAY)

        # 尝试点击"查看更多"按钮（如果存在）
        if click_load_more(driver):
            time.sleep(LOAD_RETRY_DELAY)

        # 获取当前已加载的评论项
        review_items = review_container.find_elements(By.CSS_SELECTOR, SELECTORS["review_item"])
        logger.info("第 {} 次检查，已加载 {} 条评论", attempt, len(review_items))

        if len(review_items) >= min_count:
            return review_items

    raise TimeoutException(
        f"在 {MAX_LOAD_RETRIES} 次尝试后，评论仅加载了 {len(review_items)} 条，"
        f"未达到要求的 {min_count} 条"
    )


def wait_for_reviews_reload(driver, timeout: int = 15) -> list:
    """
    等待评论区重新渲染，获取当前页的评论元素列表
    
    在翻页后调用，等待 review_item 元素刷新到 DOM 中。
    通过检测评论项数量的变化来判断页面是否已切换。
    
    Args:
        driver (webdriver.Edge): 浏览器驱动实例
        timeout (int): 最大等待时间（秒）
        
    Returns:
        list: 当前页的评论元素列表
    """
    time.sleep(2)  # 等待翻页动画和DOM更新
    
    wait = WebDriverWait(driver, timeout)
    container = wait.until(
        EC.presence_of_element_located((By.CSS_SELECTOR, SELECTORS["review_container"]))
    )
    time.sleep(1)  # 等待评论项完全渲染
    review_items = container.find_elements(By.CSS_SELECTOR, SELECTORS["review_item"])
    logger.info("当前页加载了 {} 条评论", len(review_items))
    return review_items


def get_current_page(driver) -> int:
    """
    获取当前分页器激活的页码
    
    Args:
        driver (webdriver.Edge): 浏览器驱动实例
        
    Returns:
        int: 当前页码，获取失败返回 None
    """
    current_page_selectors = [
        "[class*='pagination'][class*='active'] a",
        "[class*='ant-pagination-item-active']",
        "li[class*='active'][class*='page'] a",
        "[class*='active'][class*='number']",
    ]
    
    for selector in current_page_selectors:
        try:
            elem = driver.find_element(By.CSS_SELECTOR, selector)
            text = elem.text.strip()
            if text:
                page_num = int(text)
                logger.debug("检测到当前页码: {}", page_num)
                return page_num
        except (NoSuchElementException, ValueError):
            continue
    
    return None


def click_page_button(driver, target_page: int) -> bool:
    """
    点击分页器中的指定页码按钮，翻页到目标页
    
    优先使用直接页码点击，若找不到页码按钮则尝试连续点击"下一页"。
    支持多套 XPath 选择器，适配不同版本的页面结构。
    
    Args:
        driver (webdriver.Edge): 浏览器驱动实例
        target_page (int): 目标页码
        
    Returns:
        bool: 是否成功翻页
    """
    # 策略一：直接点击目标页码
    for xpath_template in SELECTORS["page_button_xpath"]:
        xpath = xpath_template.format(page=target_page)
        try:
            btn = driver.find_element(By.XPATH, xpath)
            if btn.is_displayed():
                driver.execute_script("arguments[0].click();", btn)
                logger.info("直接点击第 {} 页按钮成功", target_page)
                return True
        except NoSuchElementException:
            continue
    
    # 策略二：连续点击"下一页"按钮逐页翻到目标页
    logger.warning("未找到第 {} 页按钮，尝试连续点击'下一页'翻页...", target_page)
    
    # 先尝试获取当前页码
    current_page = get_current_page(driver)
    if current_page:
        clicks_needed = target_page - current_page
    else:
        # 无法获取当前页码，默认从第1页开始计算点击次数
        clicks_needed = target_page - 1
    
    if clicks_needed <= 0:
        logger.info("当前已在第{}页或更晚页", target_page)
        return True
        
    logger.info("当前在第{}页，需要点击{}次'下一页'", current_page or 1, clicks_needed)
    
    for _ in range(clicks_needed):
        clicked = False
        for xpath in SELECTORS["next_page_button_xpath"]:
            try:
                btn = driver.find_element(By.XPATH, xpath)
                if btn.is_displayed() and btn.is_enabled():
                    driver.execute_script("arguments[0].click();", btn)
                    logger.info("点击'下一页'按钮")
                    time.sleep(2)
                    clicked = True
                    break
            except NoSuchElementException:
                continue
        
        if not clicked:
            logger.warning("未找到可用的'下一页'按钮")
            return False
    
    return True


# ============================================================================
# 图片下载
# ============================================================================
def download_image(url: str, output_dir: str, index: int) -> bool:
    """
    下载单张图片到本地（带URL去重、格式校验）

    Args:
        url (str): 图片网络地址
        output_dir (str): 输出目录
        index (int): 图片序号

    Returns:
        bool: 下载是否成功
    """
    img_hash = get_image_hash(url)
    ext = os.path.splitext(url.split("?")[0])[1] or ".jpg"
    filename = f"review_10_img_{index:03d}_{img_hash}{ext}"
    filepath = os.path.join(output_dir, filename)

    # 去重检查：如果文件已存在且有效，直接跳过
    if os.path.exists(filepath) and is_valid_image(filepath):
        logger.info("文件已存在且有效，跳过: {}", filename)
        return True

    try:
        headers = {
            "User-Agent": get_random_user_agent(),
            "Referer": "https://vacations.ctrip.com/"
        }
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()

        with open(filepath, "wb") as f:
            f.write(response.content)

        # 校验是否为真实图片
        if not is_valid_image(filepath):
            os.remove(filepath)
            logger.warning("下载内容非有效图片，已删除: {}", filename)
            return False

        logger.success("已保存: {}", filename)
        return True

    except Timeout:
        logger.error("下载超时: {}", url)
    except ConnectionError:
        logger.error("连接失败，可能被封锁: {}", url)
    except requests.HTTPError as e:
        logger.error("HTTP错误 [{}]: {}", e.response.status_code, url)
    except PermissionError:
        logger.error("权限不足，无法写入: {}", filepath)
    except Exception as e:
        logger.error("下载失败 [{}]: {} - {}", type(e).__name__, url, e)

    return False


def download_single_image(url: str, output_dir: str, page: int, 
                          review_index: int, image_index: int) -> bool:
    """
    下载单张图片（支持页码和评论序号命名）

    Args:
        url (str): 图片网络地址
        output_dir (str): 输出目录
        page (int): 所属页码
        review_index (int): 所属评论序号
        image_index (int): 图片序号

    Returns:
        bool: 下载是否成功
    """
    img_hash = get_image_hash(url)
    ext = os.path.splitext(url.split("?")[0])[1] or ".jpg"
    filename = f"page{page}_review{review_index:02d}_img{image_index:02d}_{img_hash}{ext}"
    filepath = os.path.join(output_dir, filename)

    # 去重检查：如果文件已存在且有效，直接跳过
    if os.path.exists(filepath) and is_valid_image(filepath):
        logger.debug("文件已存在，跳过: {}", filename)
        return True

    try:
        headers = {
            "User-Agent": get_random_user_agent(),
            "Referer": "https://vacations.ctrip.com/"
        }
        response = requests.get(url, headers=headers, timeout=15)
        response.raise_for_status()

        with open(filepath, "wb") as f:
            f.write(response.content)

        # 校验是否为真实图片
        if not is_valid_image(filepath):
            os.remove(filepath)
            logger.warning("下载内容非有效图片，已删除: {}", filename)
            return False

        logger.success("[Page{}/Review{}] 已保存: {}", 
                     page, review_index, filename)
        return True

    except Timeout:
        logger.error("下载超时: {}", url)
    except ConnectionError:
        logger.error("连接失败，可能被封锁: {}", url)
    except requests.HTTPError as e:
        logger.error("HTTP错误 [{}]: {}", e.response.status_code, url)
    except PermissionError:
        logger.error("权限不足，无法写入: {}", filepath)
    except Exception as e:
        logger.error("下载失败 [{}]: {} - {}", type(e).__name__, url, e)

    return False


def batch_download_images(image_urls: list, output_dir: str) -> tuple:
    """
    使用线程池批量下载图片

    Args:
        image_urls (list): 图片URL列表
        output_dir (str): 输出目录

    Returns:
        tuple: (成功数量, 失败数量)
    """
    if not image_urls:
        logger.warning("图片URL列表为空")
        return 0, 0

    logger.info("开始批量下载 {} 张图片，最大并发数: {}", len(image_urls), MAX_DOWNLOAD_WORKERS)

    completed = 0
    failed = 0
    tasks = [(url, output_dir, i + 1) for i, url in enumerate(image_urls)]

    with ThreadPoolExecutor(max_workers=MAX_DOWNLOAD_WORKERS) as executor:
        future_to_url = {
            executor.submit(download_image, *task): task[0]
            for task in tasks
        }

        for future in as_completed(future_to_url):
            url = future_to_url[future]
            try:
                if future.result():
                    completed += 1
                else:
                    failed += 1
            except Exception as e:
                logger.error("任务异常 [{}]: {}", url, e)
                failed += 1

    logger.info("批量下载完成: 成功 {} 张，失败 {} 张", completed, failed)
    return completed, failed


# ============================================================================
# 主函数
# ============================================================================
def main():
    """
    主函数：翻页抓取携程详情页第5-6页评论数据（每页前10条）并保存为JSON
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    os.makedirs("logs", exist_ok=True)

    driver = init_driver()

    try:
        logger.info("正在打开目标页面: {}", TARGET_URL)
        driver.get(TARGET_URL)

        # ========================================================================
        # 阶段一：等待评论区容器加载
        # ========================================================================
        logger.info("正在等待评论区容器加载...")
        _ = ensure_reviews_loaded(driver, 1)

        # ========================================================================
        # 阶段二：翻页爬取第5-6页评论（每页前10条）
        # ========================================================================
        all_reviews = []
        all_image_urls = []  # 收集所有图片URL

        for page in range(TARGET_PAGE_START, TARGET_PAGE_END + 1):
            logger.info("=" * 60)
            logger.info("正在翻到第 {} 页...", page)

            if not click_page_button(driver, page):
                logger.error("无法翻到第 {} 页，终止后续翻页", page)
                break

            # 等待当前页评论加载
            review_items = wait_for_reviews_reload(driver)

            if not review_items:
                logger.warning("第 {} 页没有找到评论", page)
                continue

            # 解析当前页前 N 条评论
            scrape_limit = min(MAX_REVIEWS_PER_PAGE, len(review_items))
            logger.info(
                "第 {} 页共 {} 条评论，解析前 {} 条",
                page, len(review_items), scrape_limit
            )

            for idx in range(scrape_limit):
                item = review_items[idx]

                driver.execute_script(
                    "arguments[0].scrollIntoView({behavior: 'smooth', block: 'center'});",
                    item
                )
                time.sleep(0.5)

                review_info = parse_review_item(item, index=idx + 1)
                review_info["page"] = page  # 标记所属页码
                all_reviews.append(review_info)

                # 收集图片URL（按配置过滤）
                if DOWNLOAD_IMAGES:
                    for img_idx, img_url in enumerate(review_info["image_urls"], 1):
                        # 如果配置了特定评论索引，只收集该评论的图片
                        if IMAGE_DOWNLOAD_REVIEW_INDEX > 0 and (idx + 1) != IMAGE_DOWNLOAD_REVIEW_INDEX:
                            continue
                        all_image_urls.append({
                            "url": img_url,
                            "page": page,
                            "review_index": idx + 1,
                            "image_index": img_idx,
                            "filename": f"page{page}_review{idx+1:02d}_img{img_idx:02d}"
                        })

                logger.info(
                    "[第{}页 评论 {}/{}] {} | 评分:{} | 图片:{} | 内容:{}...",
                    page,
                    idx + 1,
                    scrape_limit,
                    review_info["user_name"] or "未知用户",
                    review_info["rating"] or "无",
                    len(review_info["image_urls"]),
                    review_info["content"][:30] if review_info["content"] else ""
                )

            # 翻页间隔随机延迟，降低反爬风险
            delay = random.uniform(*DOWNLOAD_DELAY_RANGE)
            logger.info("翻页间隔等待 {:.1f} 秒...", delay)
            time.sleep(delay)

        # ========================================================================
        # 阶段三：保存所有评论数据为 JSON
        # ========================================================================
        json_path = os.path.join(OUTPUT_DIR, REVIEWS_OUTPUT_FILE)
        save_reviews_to_json(all_reviews, json_path)
        logger.success(
            "评论数据已保存！共爬取第{}-{}页 {} 条评论",
            TARGET_PAGE_START, TARGET_PAGE_END, len(all_reviews)
        )

        # ========================================================================
        # 阶段四：批量下载所有图片
        # ========================================================================
        if all_image_urls:
            logger.info("开始下载第{}-{}页 {} 张图片...", 
                     TARGET_PAGE_START, TARGET_PAGE_END, len(all_image_urls))
            
            download_completed = 0
            download_failed = 0
            
            for img_info in all_image_urls:
                url = img_info["url"]
                page = img_info["page"]
                review_idx = img_info["review_index"]
                img_idx = img_info["image_index"]
                
                # 下载图片
                if download_single_image(
                    url, OUTPUT_DIR, 
                    page=page, 
                    review_index=review_idx,
                    image_index=img_idx
                ):
                    download_completed += 1
                else:
                    download_failed += 1
                
                # 下载间隔随机延迟，降低反爬风险
                time.sleep(random.uniform(0.5, 1.5))
            
            logger.success(
                "图片下载完成！成功 {}/{} 张（第{}-{}页）",
                download_completed, len(all_image_urls),
                TARGET_PAGE_START, TARGET_PAGE_END
            )

    except TimeoutException as e:
        logger.error("等待超时: {}", e)
    except Exception as e:
        logger.error("运行过程中发生错误: {}", e)
    finally:
        driver.quit()
        logger.info("浏览器驱动已关闭")


if __name__ == "__main__":
    main()
