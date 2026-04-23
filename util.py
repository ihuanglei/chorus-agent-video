import logging
import time
import json
import asyncio
from playwright.async_api import async_playwright

logger = logging.getLogger("Video<douyin>")


async def get_douyin_video_url(douyin_url: str) -> str | None:
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-web-security",
            ],
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        page = await context.new_page()
        video_url = [None]

        def on_response(resp):
            if video_url[0]:
                return
            url = resp.url
            if "douyinvod" in url:
                video_url[0] = url

        page.on("response", on_response)

        await page.goto(douyin_url, timeout=30000, wait_until="domcontentloaded")

        try:
            await page.wait_for_selector("video", timeout=30000)
        except Exception:
            logging.warning("video element not found in 30s, trying CDN...")

        # 额外等待 CDN 响应（最多 45 秒）
        deadline = time.time() + 45
        while not video_url[0] and time.time() < deadline:
            await asyncio.sleep(0.5)

        # DOM 提取 - 只认 douyinvod.com
        if not video_url[0]:
            try:
                # evaluate 也需要 await
                info = await page.evaluate(
                    """() => {
                    const v = document.querySelector('video');
                    if (!v) return null;
                    return JSON.stringify({
                        src: v.src,
                        currentSrc: v.currentSrc,
                        readyState: v.readyState,
                        duration: v.duration
                    });
                }"""
                )
                if info:
                    data = json.loads(info)
                    cs = data.get("currentSrc")
                    if cs and len(cs) > 20 and "douyinvod.com" in cs:
                        video_url[0] = cs
            except Exception as e:
                logger.error(f"[DOM] error: {e}")

        await browser.close()
        return video_url[0]
