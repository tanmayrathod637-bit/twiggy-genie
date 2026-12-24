from playwright.sync_api import sync_playwright
import os

with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.getenv("CHROME_PATH"))
    page = b.new_page(viewport={"width": 1280, "height": 850})
    page.on("pageerror", lambda x: print("ERROR", x))
    page.set_default_timeout(8000)
    page.goto(
        os.getenv("BASE_URL", "http://localhost:8000"), wait_until="domcontentloaded"
    )
    page.wait_for_selector(".hero")
    page.wait_for_timeout(2000)
    page.screenshot(path="screens/home.png")
    page.set_viewport_size({"width": 390, "height": 844})
    page.screenshot(path="screens/mobile.png")
    page.set_viewport_size({"width": 1280, "height": 850})
    page.fill(".prompt input", "spicy veg under 300")
    page.press(".prompt input", "Enter")
    page.locator(".dish button").first.click()
    page.locator('button:has-text("Yes, confirm")').first.wait_for()
    page.screenshot(path="screens/chat.png")
    page.locator('button:has-text("Yes, confirm")').first.click()
    page.wait_for_selector("text=Order placed!")
    print("Browser OK")
    b.close()
