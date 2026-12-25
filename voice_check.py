"""Run against a local instance. Mock browser speech APIs, use real chat and cart routes."""

import os
from playwright.sync_api import sync_playwright, expect

STUB = """
window.spoken=[];
window.SpeechRecognition=class {
  start(){window.rec=this}
  stop(){this.onend()}
  abort(){this.onend()}
};
window.result=(transcript,isFinal)=>{
 const row=[{transcript}]; row.isFinal=isFinal;
 rec.onresult({results:[row]});
};
window.SpeechSynthesisUtterance=class{constructor(text){this.text=text}};
Object.defineProperty(window,'speechSynthesis',{value:{
 getVoices:()=>['en-IN','hi-IN','ta-IN'].map(lang=>({lang})),
 cancel(){},speak(u){spoken.push([u.lang,u.text])}
}});
"""
with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("CHROME_PATH"), args=["--no-sandbox"]
    )
    page = browser.new_page(
        viewport={"width": 390, "height": 844}, reduced_motion="reduce"
    )
    page.set_default_timeout(14000)
    page.add_init_script(STUB)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(
        os.getenv("BASE_URL", "http://127.0.0.1:8045"), wait_until="domcontentloaded"
    )
    select = page.locator(".micLang")
    field = page.locator(".prompt input")
    mic = page.locator(".prompt .mic")
    send = page.locator('[aria-label="Send"]')
    select.select_option("hi-IN")
    assert select.locator("option").count() == 8
    page.reload(wait_until="domcontentloaded")
    expect(select).to_have_value("hi-IN")
    mic.click()
    assert page.evaluate("rec.lang") == "hi-IN"
    page.evaluate("result('हाँ',false)")
    expect(send).to_be_disabled()
    page.evaluate("rec.onerror({error:'not-allowed'})")
    expect(field).to_have_value("")
    expect(page.locator(".speechNote")).to_contain_text("Allow microphone")
    mic.click()
    page.evaluate("result('मुझे पनीर तीन सौ रुपये के अंदर चाहिए',true);rec.onend()")
    expect(send).to_be_enabled()
    assert page.locator(".turn").count() == 0
    send.click()
    page.locator(".readReply").first.click()
    assert page.evaluate("spoken[0][0]") == "hi-IN"
    assert "रुपये" in page.evaluate("spoken[0][1]")
    page.locator(".readReply").first.click()
    page.locator(".dish button:not(.pinTaste)").first.click()
    page.get_by_text("Yes, confirm", exact=False).first.wait_for(state="attached")
    mic.click()
    page.evaluate("result('हाँ',true);rec.onend()")
    expect(field).to_have_value("हाँ")
    assert page.locator(".turn").count() == 2
    assert not page.locator("text=Order placed!").count()
    field.fill("नहीं")
    send.click()
    expect(page.locator(".turn").last).to_contain_text("Order nahi kiya")
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    assert not errors, errors
    print("Voice UI OK")
    browser.close()
