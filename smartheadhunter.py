#!/usr/bin/env python3
import pandas as pd
from jobspy import scrape_jobs
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage
import PyPDF2
import os
import argparse
import re
import datetime
import hashlib
import subprocess

def extract_resume_text(pdf_path):
    if not os.path.exists(pdf_path):
        print(f"[WARNING] Cannot find resume file: {pdf_path}")
        return ""
    text = ""
    try:
        with open(pdf_path, 'rb') as file:
            reader = PyPDF2.PdfReader(file)
            for page in reader.pages:
                text += page.extract_text() + "\n"
        print(f"[SUCCESS] Loaded local resume: {pdf_path}")
        return text[:4000] 
    except Exception as e:
        print(f"[ERROR] Failed to read resume: {e}")
        return ""

def sanitize_filename(name):
    clean_name = re.sub(r'[^a-zA-Z0-9]', '_', str(name))
    return clean_name.strip('_')

def extract_match_score(llm_response_text):
    match = re.search(r'MATCH SCORE.*?(\d{1,3})', llm_response_text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return 0

def check_salary(row, target_yearly):
    min_amt = row.get('min_amount')
    max_amt = row.get('max_amount')
    interval = str(row.get('interval', '')).lower()

    if pd.isna(min_amt) and pd.isna(max_amt):
        return True, "No salary listed"

    amt = max_amt if pd.notna(max_amt) else min_amt
    yearly_amt = 0
    if interval == 'hourly':
        yearly_amt = amt * 2080
    elif interval == 'monthly':
        yearly_amt = amt * 12
    elif interval == 'yearly':
        yearly_amt = amt
    else:
        yearly_amt = amt if amt > 10000 else amt * 2080

    if yearly_amt >= target_yearly:
        return True, f"Up to ${yearly_amt:,.0f}/yr"
    else:
        return False, f"Too low: ${yearly_amt:,.0f}/yr"

def scrape_hms_careers():
    # Placeholder for custom Harvard Medical School scraper
    return pd.DataFrame()

def trigger_autofill(job_url, folder_path, score):
    print(f"   🚀 [AUTOFILL TRIGGERED] Match score is {score}%! Launching the browser agent...")
    try:
        subprocess.run(["python3", "autofill_agent.py", "--url", job_url, "--folder", folder_path])
    except Exception as e:
        print(f"   ❌ [ERROR] Failed to launch autofill_agent.py: {e}")

def get_valid_resume_path(provided_path):
    default_path = "resume/my_resume.pdf"
    
    # 1. If user didn't provide a flag, check if the default exists
    if not provided_path:
        if os.path.exists(default_path):
            print(f"[INFO] No --resume flag provided. Found default resume at '{default_path}'.")
            provided_path = default_path
        else:
            print("\n❌ [ERROR] No resume provided and default 'resume/my_resume.pdf' not found.")
            # Prompt the user interactively!
            provided_path = input("Please enter the path to your PDF resume (or press Enter to exit): ").strip()
            if not provided_path:
                return None

    # 2. Enforce the PDF format requirement
    if not provided_path.lower().endswith('.pdf'):
        print(f"\n❌ [ERROR] Invalid format: '{provided_path}'")
        print("💡 AutoJobHunter requires your resume to be in .pdf format.")
        return None

    # 3. Final check to ensure the file actually exists on the drive
    if not os.path.exists(provided_path):
        print(f"\n❌ [ERROR] Could not find a file at: '{provided_path}'")
        return None

    return provided_path

def main(args):
    # RUN THE NEW VALIDATION CHECK
    valid_resume = get_valid_resume_path(args.resume)
    if not valid_resume:
        print("Exiting AutoJobHunter. Please provide a valid PDF resume to continue.")
        return

    print(f"🕵️  [1/4] Initializing Stealth Mode... Loading resume: {valid_resume}")
    my_resume_text = extract_resume_text(valid_resume)
    if not my_resume_text:
        return

    print("🌐 [2/4] Scraping jobs from target platforms...")
    
    # UPGRADE: Nationwide search with expanded keywords
    search_locations = ["United States"]
    search_terms = ["Bioinformatics", "Bioinformatician", "Computational Biology"]
    all_jobs = []

    for loc in search_locations:
        for term in search_terms:
            print(f"   -> Scanning area: {loc} for '{term}'...")
            try:
                jobs = scrape_jobs(
                    site_name=["indeed", "linkedin"],
                    search_term=term,
                    location=loc,
                    results_wanted=30, # Increased to catch jobs deeper in the results
                    hours_old=168,     
                    country_usa=True
                )
                if not jobs.empty:
                    all_jobs.append(jobs)
            except Exception as e:
                print(f"❌ [ERROR] Failed to scrape {loc} for {term}: {e}")
            
    final_jobs = pd.concat(all_jobs, ignore_index=True) if all_jobs else pd.DataFrame()
    final_jobs = pd.concat([final_jobs, scrape_hms_careers()], ignore_index=True)

    if final_jobs.empty:
        print("[WARNING] No jobs found.")
        return

    # Drop duplicates so we don't process the same job found under different keywords
    final_jobs = final_jobs.drop_duplicates(subset=['job_url'])
    print(f"✅ Successfully scraped {len(final_jobs)} unique jobs! Starting salary filter...\n")

    print("🧠 [3/4] Waking up LLM for cross-referencing and scoring...")
    llm = ChatOllama(model="qwen3.5:35b", temperature=0.1)

    output_base_dir = "outputs"
    os.makedirs(output_base_dir, exist_ok=True)
    summary_data = []

    for index, row in final_jobs.iterrows():
        title = str(row.get('title', 'Unknown'))
        company = str(row.get('company', 'Unknown'))
        job_url = str(row.get('job_url', 'No URL'))
        description = str(row.get('description', ''))
        short_desc = description[:3000]

        if len(short_desc.strip()) < 100:
            continue

        is_passed, salary_info = check_salary(row, args.pay)
        
        print("="*80)
        print(f"🏢 TARGET: {title} @ {company} | 💰 SALARY: {salary_info}")
        
        if not is_passed:
            print(f"🚫 Salary is below the ${args.pay:,.0f}/yr baseline. Discarded.")
            print("="*80 + "\n")
            continue

        prompt = f"""
        You are a top-tier Tech/Bioinformatics Recruiter and Career Strategist.
        I am applying for this job. Here is my actual resume text:
        ---
        {my_resume_text}
        ---
        Here is the Job Description:
        ---
        {short_desc}
        ---
        Please analyze the match and output EXACTLY the following format:
        1. 🎯 MATCH SCORE: (0-100, just the number or percentage, based strictly on resume alignment)
        2. 🔍 MISSING KEYWORDS: (List 2-3 important skills)
        3. ✍️ RESUME TWEAK: (1 bullet point to rewrite)
        4. 📝 AUTO COVER LETTER: (3-paragraph tailored cover letter)
        """

        print("🤖 Salary meets criteria! Qwen is analyzing...")
        try:
            response = llm.invoke([HumanMessage(content=prompt)])
            response_text = response.content.strip()
            score = extract_match_score(response_text)
            
            date_posted_val = row.get('date_posted')
            if pd.notna(date_posted_val) and str(date_posted_val).strip():
                try:
                    post_date_str = pd.to_datetime(date_posted_val).strftime("%Y%m%d")
                except:
                    post_date_str = datetime.datetime.now().strftime("%Y%m%d")
            else:
                post_date_str = datetime.datetime.now().strftime("%Y%m%d")
                
            url_hash = hashlib.md5(job_url.encode('utf-8')).hexdigest()[:5]
            clean_company = sanitize_filename(company)[:15]
            clean_title = sanitize_filename(title)[:20]
            
            folder_name = f"{post_date_str}_{clean_company}_{clean_title}_{url_hash}_score{score}"
            job_dir = os.path.join(output_base_dir, folder_name)
            os.makedirs(job_dir, exist_ok=True)

            with open(os.path.join(job_dir, "job_description.txt"), "w", encoding="utf-8") as f:
                f.write(f"Title: {title}\nCompany: {company}\nURL: {job_url}\nPosted Date: {post_date_str}\nEstimated Salary: {salary_info}\n\n{description}")
            with open(os.path.join(job_dir, "ai_analysis_and_cover_letter.md"), "w", encoding="utf-8") as f:
                f.write(response_text)
                
            print(f"📁 Evaluation complete! Score: {score} | Saved to: {folder_name}/")
            
            summary_data.append({
                "score": score,
                "company": company,
                "title": title,
                "salary": salary_info,
                "folder": folder_name,
                "url": job_url
            })

            if args.autofill and score >= args.min_score:
                trigger_autofill(job_url, job_dir, score)

        except Exception as e:
            print(f"\n❌ [ERROR] Model processing failed: {e}")
            
        print("="*80 + "\n")

    print("📈 [4/4] Generating leaderboard report for this run...")
    if summary_data:
        summary_data.sort(key=lambda x: x["score"], reverse=True)
        report_time = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        report_path = os.path.join(output_base_dir, f"Run_Summary_{report_time}.md")
        
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(f"# AutoJobHunter Run Report ({report_time})\n\n")
            f.write(f"**Total Valid Jobs Analyzed**: {len(summary_data)}\n")
            f.write(f"**Target Salary Baseline**: ${args.pay:,.0f}/yr\n")
            f.write(f"**Autofill Trigger Score**: {args.min_score}\n\n")
            f.write("| Score | Company | Title | Estimated Salary | Local Folder | Application Link |\n")
            f.write("| :---: | :--- | :--- | :--- | :--- | :--- |\n")
            for item in summary_data:
                mark = "🚀 Autofill Triggered" if item["score"] >= args.min_score and args.autofill else ""
                f.write(f"| **{item['score']}%** | {item['company']} | {item['title']} | {item['salary']} | `{item['folder']}` | [Link]({item['url']}) {mark} |\n")
        
        print(f"🎉 Mission Accomplished! Report saved: {report_path}")
    else:
        print("[WARNING] No report generated. All jobs were likely filtered out by salary requirements.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AutoJobHunter - Automated Job Matching & Autofill")
    
    # Changed default to None so our custom logic can handle the routing interactively
    parser.add_argument("-r", "--resume", type=str, default=None, 
                        help="Path to your PDF resume (Must be .pdf format)")
    
    parser.add_argument("--autofill", action="store_true", help="Enable to automatically trigger the browser agent on high-score jobs")
    parser.add_argument("--min-score", type=int, default=80, help="Minimum score to trigger autofill (Default: 80)")
    parser.add_argument("--pay", type=int, default=120000, help="Minimum acceptable yearly salary (Default: 120000)")
    
    args = parser.parse_args()
    main(args)
    
