# AutoJobHunter 🕵️‍♂️🤖

An autonomous, privacy-first job hunting agent that scrapes job boards, filters by your salary requirements, and uses a local LLM to grade your resume against the job description and write highly tailored cover letters.

## Features
* **Multi-Platform Scraping:** Pulls active jobs from Indeed and LinkedIn across the US.
* **Strict Salary Filtering:** Automatically calculates hourly/monthly/yearly rates and discards low-ball offers.
* **100% Local AI:** Uses Ollama (Qwen) running locally. Your resume data never leaves your machine—no API keys required, and no data sold to OpenAI or Anthropic.
* **Intelligent Output:** Generates a custom folder for every high-match job containing the job description, an AI match score, keyword gap analysis, and a custom 3-paragraph cover letter.

## Prerequisites
1. **Python 3.10+**
2. **Ollama:** You must have [Ollama](https://ollama.com/) installed and running locally.
3. Pull the required model (default is Qwen 3.5 35b, but you can change this in the script to Llama 3 or smaller models if you lack the RAM):
   `ollama run qwen3.5:35b`

## Installation
1. Clone the repository:
   `git clone https://github.com/YOUR_USERNAME/AutoJobHunter.git`
2. Install the dependencies:
   `pip install -r requirements.txt`
3. Place your PDF resume in the `resume/` folder.

## Usage
Run the script from your terminal:
`python3 smartheadhunter.py --resume resume/your_resume.pdf --pay 120000`

### Arguments:
* `-r` or `--resume`: Path to your PDF resume.
* `--pay`: Minimum acceptable yearly salary (Default: 120,000).
* `--min-score`: Minimum LLM match score out of 100 to flag as a top priority.