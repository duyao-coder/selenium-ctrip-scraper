# 携程旅游详情页评论爬虫

基于 Selenium 的携程旅游景点评论数据爬取工具，支持翻页爬取和图片下载。

![Python](https://img.shields.io/badge/Python-3.11-blue)
![Selenium](https://img.shields.io/badge/Selenium-4.x-green)
![Status](https://img.shields.io/badge/Status-Active-green)

## 功能特性

- ✅ 翻页爬取携程评论区（支持指定页码范围）
- ✅ 解析评论数据：用户名、评分、内容、时间、点赞数、图片URL
- ✅ 批量下载评论附带图片
- ✅ 反爬措施：User-Agent轮换、随机延迟、指纹伪装
- ✅ 多重选择器备选，适配页面改版
- ✅ 日志记录（Loguru）

## 快速开始

### 1. 安装依赖

```bash
pip install selenium loguru selenium-stealth webdriver-manager requests
```

### 2. 配置 Edge 驱动

确保本地已安装 Microsoft Edge WebDriver：
- 驱动路径：`D:\webdriver\edgedriver_win64 (1)\msedgedriver.exe`
- 或使用 `webdriver-manager` 自动下载（需网络连接）

### 3. 运行

```bash
python 1.py
```

## 配置说明

| 配置项 | 默认值 | 说明 |
|--------|-------|------|
| `TARGET_PAGE_START` | 5 | 起始页码 |
| `TARGET_PAGE_END` | 6 | 结束页码 |
| `MAX_REVIEWS_PER_PAGE` | 10 | 每页爬取评论数 |
| `DOWNLOAD_IMAGES` | True | 是否下载图片 |
| `IMAGE_DOWNLOAD_REVIEW_INDEX` | 10 | 只下载第N条评论的图片（0=全部） |

### 修改目标页面

编辑 `1.py` 中的 `TARGET_URL`：

```python
TARGET_URL = (
    "https://vacations.ctrip.com/travel/detail/p3566821/"
    "?city=2&ctm_ref=vactang_scene_40000019"
    "#ctm_ref=hp_group_pt_pro_01"
)
```

## 输出结果

### 目录结构

```
selenium/
├── 1.py                    # 主程序
├── images/
│   ├── reviews.json         # 评论数据（JSON）
│   ├── page5_review01_*.jpg  # 第5页评论图片
│   └── page6_review01_*.jpg  # 第6页评论图片
└── logs/
    └── spider_2026-05-11.log  # 日志文件
```

### JSON 数据格式

```json
{
  "source_url": "https://vacations.ctrip.com/...",
  "scraped_at": "2026-05-11 10:45:44",
  "total_count": 20,
  "reviews": [
    {
      "index": 1,
      "user_name": "小西西SJ",
      "rating": 5.0,
      "content": "整个行程可以，价格也不贵...",
      "publish_time": "2026-01-17发表于上海",
      "useful_count": 4,
      "image_urls": ["https://..."],
      "page": 5
    }
  ]
}
```

### 图片命名规则

```
page{页码}_review{评论序号}_img{图片序号}_{MD5前8位}.jpg
```

示例：`page5_review10_img01_294824ec.jpg`

## 反爬配置详情

### 1. 浏览器参数

```python
EDGE_OPTIONS_ARGS = [
    "--headless=new",           # 无头模式
    "--disable-gpu",          # 禁用GPU
    "--no-sandbox",          # 禁用沙箱
    "--disable-dev-shm-usage",
    "--window-size=1920,1080",
    "--disable-blink-features=AutomationControlled",  # 隐藏自动化特征
]
```

### 2. CDP 指纹隐藏

```python
driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
    "source": "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
})
```

### 3. 随机延迟

```python
DOWNLOAD_DELAY_RANGE = (3, 8)  # 下载间隔3-8秒随机
IMAGE_DOWNLOAD_DELAY = (0.5, 1.5)  # 图片下载间隔
```

## 页面选择器

选择器配置在 `SELECTORS` 字典中，支持多套备选：

| 字段 | 选择器示例 |
|------|-----------|
| `review_container` | `#js_Review` |
| `review_item` | `.ct-review-list-item` |
| `load_more_buttons` | `//a[contains(text(), '查看更多')]` |
| `page_button_xpath` | `//li[contains(@class, 'ant-pagination-item')]//a[text()='{page}']` |

## 注意事项

1. **网络要求**：首次运行需连接网络下载 WebDriver
2. **运行频率**：建议每次间隔>30秒，避免IP被封
3. **图片去重**：已下载图片会自动跳过（按URL MD5去重）
4. **驱动版本**：需与 Edge 浏览器版本匹配

## 项目结构

```
1.py
├── 配置区           # 目标URL、翻页配置、选择器
├── 工具函数         # UA轮换、哈希计算、图片校验
├── 评论解析函数    # parse_review_item()
├── 浏览器操作函数  # init_driver、click_page_button
├── 图片下载函数    # download_single_image
└── main()         # 主流程
```

## 依赖版本

- Python: 3.11+
- selenium: 4.x
- requests: 2.x
- loguru: 0.7.x
- webdriver-manager: 4.x
- selenium-stealth: 1.0.6

## 许可证

MIT License