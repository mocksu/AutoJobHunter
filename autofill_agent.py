#!/usr/bin/env python3
import asyncio
import json
import re
import os
import argparse
from playwright.async_api import async_playwright
from playwright_stealth import Stealth
from langchain_ollama import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage

def get_llm():
    return ChatOllama(
        model="llama3.3:70b",
        temperature=0.1,
        format="json" 
    )

# UPGRADE 1: Extract the 'current_value' so the AI knows what is already typed in the box
JS_EXTRACT_ELEMENTS = """
() => {
    const elements = document.querySelectorAll('input, textarea, select, button, a');
    const interactable = [];
    
    let idCounter = 0;
    elements.forEach(el => {
        if (el.offsetParent === null) return; 
        
        let labelText = '';
        if (el.labels && el.labels.length > 0) {
            labelText = el.labels[0].innerText;
        } else {
            labelText = el.getAttribute('placeholder') || el.getAttribute('name') || el.innerText || el.getAttribute('aria-label');
        }
        
        labelText = (labelText || '').trim().substring(0, 50);
        if (!labelText && el.tagName.toLowerCase() === 'a') return; 
        
        let currentValue = '';
        if (el.tagName.toLowerCase() === 'input' || el.tagName.toLowerCase() === 'textarea') {
            currentValue = el.value || '';
        }
        
        const tempId = 'agent-element-' + idCounter++;
        el.setAttribute('data-agent-id', tempId);

        interactable.push({
            agent_id: tempId,
            tag: el.tagName.toLowerCase(),
            type: el.getAttribute('type') || 'text',
            label: labelText,
            current_value: currentValue.substring(0, 100)
        });
    });
    return interactable;
}
"""

async def run_agentic_loop(url: str, user_profile: str):
    print(f"[SYSTEM] Initializing Standalone Browser Agent for: {url}")
    llm = get_llm()
    
    # UPGRADE 2: Explicit instructions to check the current_value and move on
    system_prompt = SystemMessage(content="""
    You are an autonomous Job Application Web Agent. 
    Your goal is to fill out job application forms based on the User Profile provided.
    
    You will receive a list of interactable elements on the current webpage. Each element has a 'current_value' showing what is already typed inside it.
    Analyze the elements and decide the SINGLE next best action.
    
    CRITICAL RULES:
    1. If an input field ALREADY contains the correct information in its 'current_value', DO NOT fill it again. Move to the next logical step (like clicking 'Next', 'Continue', or the next empty field).
    2. Look out for buttons or links that say 'Next', 'Continue', 'Apply Now', 'Continue with Google'.
    3. NEVER click any button that implies final submission (e.g., 'Submit Application', 'Place Order', 'Send', 'Submit'). Output the 'stop' action instead.
    
    You must output ONLY a valid JSON object with the following structure:
    {
        "action": "fill" | "click" | "stop",
        "agent_id": "the target element ID (e.g., agent-element-5)",
        "value": "the text to type (if action is fill)",
        "reasoning": "brief explanation of why you chose this action"
    }
    """)

    async with async_playwright() as p:
        profile_dir = os.path.join(os.getcwd(), "browser_profile")
        
        context = await p.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            headless=False,
            slow_mo=500,
            channel="chrome" 
        )
        
        await Stealth().apply_stealth_async(context)
        
        page = context.pages[0] if context.pages else await context.new_page()
        
        print(f"[SYSTEM] Browser profile saved at: {profile_dir}")
        print("[SYSTEM] Navigating to target URL...")
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(3000) 
        except Exception as e:
            print(f"[WARNING] Page load took too long, but continuing anyway: {e}")

        max_steps = 15
        step = 1
        
        while step <= max_steps:
            if len(context.pages) > 0:
                page = context.pages[-1]
                await page.bring_to_front()
            
            page_title_raw = await page.title()
            page_title = page_title_raw.lower()
            
            if "moment" in page_title or "attention required" in page_title or "security measure" in page_title or "cloudflare" in page_title:
                print("\n[SYSTEM] 🛑 ANTI-BOT WALL DETECTED (Cloudflare)!")
                print("[SYSTEM] 👉 The agent is pausing. Please manually click the 'Verify you are human' checkbox in the browser.")
                try:
                    await page.wait_for_function('!document.title.toLowerCase().includes("moment")', timeout=60000)
                    print("[SYSTEM] ✅ Security cleared! Resuming agent workflow...")
                    await page.wait_for_timeout(3000) 
                except Exception:
                    print("[ERROR] Timed out waiting for human to solve the Captcha.")
                    break
                
            print(f"\n--- Step {step} ---")
            print(f"[AGENT] Observing the webpage (Tab: {page_title_raw})...")
            
            elements = await page.evaluate(JS_EXTRACT_ELEMENTS)
            
            if not elements:
                print("[AGENT] No interactable elements found on this tab. Waiting 5s to see if it loads...")
                await page.wait_for_timeout(5000)
                elements = await page.evaluate(JS_EXTRACT_ELEMENTS)
                if not elements:
                    print("[AGENT] Still empty. Stopping.")
                    break
                
            elements_json = json.dumps(elements, indent=2)
            
            prompt = f"""
            User Profile / Resume Context / Cover Letter:
            {user_profile}
            
            Current Webpage Elements:
            {elements_json}
            
            What is the next action? Return ONLY JSON.
            """
            
            print(f"[AGENT] Thinking... (Asking local {llm.model} model)")
            try:
                response = llm.invoke([system_prompt, HumanMessage(content=prompt)])
                raw_output = response.content.strip()
                raw_output = re.sub(r'^```json\s*', '', raw_output)
                raw_output = re.sub(r'\s*```$', '', raw_output)
                decision = json.loads(raw_output)
            except Exception as e:
                print(f"[ERROR] LLM failed to output valid JSON: {e}")
                print(f"[DEBUG] Raw output: {response.content}")
                break
                
            action = decision.get("action")
            target_id = decision.get("agent_id")
            value = decision.get("value", "")
            reasoning = decision.get("reasoning", "No reason provided")
            
            print(f"[AGENT DECISION] Action: {action.upper()} | Target: {target_id} | Value: '{value}'")
            print(f"[AGENT REASONING] {reasoning}")
            
            if action == "stop":
                print("[SYSTEM] Agent reached the safety stop condition.")
                break
                
            if action == "fill" and target_id:
                selector = f"[data-agent-id='{target_id}']"
                try:
                    await page.fill(selector, value)
                    print(f"[ACTION] Successfully typed into {target_id}")
                except Exception as e:
                    print(f"[ERROR] Failed to fill {target_id}: {e}")
                    
            elif action == "click" and target_id:
                selector = f"[data-agent-id='{target_id}']"
                try:
                    await page.evaluate(f"const el = document.querySelector(`{selector}`); if(el) el.removeAttribute('target');")
                    await page.click(selector)
                    print(f"[ACTION] Successfully clicked {target_id}")
                    await page.wait_for_timeout(4000) 
                except Exception as e:
                    print(f"[ERROR] Failed to click {target_id}: {e}")
            else:
                print("[WARNING] Unrecognized action or missing target.")
            
            step += 1
            await page.wait_for_timeout(1000) 
            
        print("\n[SYSTEM] Agent workflow paused. Leaving browser open for 30 seconds for manual review...")
        print("[SYSTEM] NOTE: If you log into Google or accept cookies now, it will be remembered for the next run!")
        await page.wait_for_timeout(30000)
        await context.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True, help="The URL of the job application")
    parser.add_argument("--folder", required=False, default=".", help="The folder containing context")
    args = parser.parse_args()

    profile_path = os.path.join(args.folder, "ai_analysis_and_cover_letter.md")
    user_context = """
    Name: Mousheng Xu
    Email: moushengxu@gmail.com
    Phone: 1.617.751.8442
    Role: Senior Bioinformatics Expert
    """
    
    if os.path.exists(profile_path):
        try:
            with open(profile_path, "r", encoding="utf-8") as f:
                user_context = f.read()
        except Exception as e:
            print(f"[WARNING] Could not read context file: {e}")
    else:
        print("[SYSTEM] No folder provided or found. Using default test profile.")
            
    print("[SYSTEM] Starting the AutoJobHunter Agent Engine...")
    asyncio.run(run_agentic_loop(args.url, user_context))
