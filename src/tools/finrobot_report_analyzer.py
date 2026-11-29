"""
FinRobot Financial Report Analyzer for AdversarialIQ.
Adapted from AI4Finance FinRobot (finrobot_autogen/finrobot/functional/analyzer.py).

Provides structured prompt-builders for LLM-driven financial statement analysis:
- Income statement analysis (revenue trends, margins, EPS)
- Balance sheet analysis (liquidity, solvency, equity)
- Cash flow analysis (operating/investing/financing)
- Risk assessment (top 3 key risk factors)
- Company description overview
- Full synthesis across all analyses

These are PURE PROMPT ENGINEERING tools — no fine-tuning, no model loading.
All outputs feed into AdversarialIQ's LLMManager.generate() pipeline.
"""

import logging
from textwrap import dedent
from typing import Any, Dict, List, Optional

logger = logging.getLogger("FinRobotReportAnalyzer")


# ---------------------------------------------------------------------------
# Individual statement prompt builders
# ---------------------------------------------------------------------------

def build_income_analysis_prompt(
    sym: str,
    income_data: Optional[Dict[str, Any]] = None,
    mda_section: Optional[str] = None,
) -> str:
    """Build FinRobot income statement analysis prompt.

    Args:
        sym: Ticker symbol (e.g. "NVDA")
        income_data: Dict with keys like revenue, gross_profit, operating_income,
                     net_income, eps_ttm, gross_margin_pct, op_margin_pct, net_margin_pct.
                     May be None if data unavailable — prompt will note missing data.
        mda_section: Optionally pre-extracted MD&A text from 10-K or earnings call.

    Returns:
        A structured LLM prompt string.
    """
    # Build data block
    data_lines = [f"Company: {sym}"]
    if income_data:
        for k, v in income_data.items():
            data_lines.append(f"  {k}: {v}")
    else:
        data_lines.append("  [Income data unavailable — use known public financials for this ticker]")

    data_block = "\n".join(data_lines)
    mda_block = f"\nManagement Discussion (MD&A excerpt):\n{mda_section.strip()}" if mda_section else ""

    instruction = dedent("""
        Conduct a comprehensive analysis of this company's income statement for the most recent period.
        Cover:
        1. REVENUE: Year-over-Year change, primary revenue drivers, geographic/segment mix if known.
        2. COST EFFICIENCY: Gross margin trend — is it expanding or compressing? Why?
        3. OPERATING LEVERAGE: Operating margin vs. gross margin spread.
        4. BOTTOM LINE: Net margin, EPS trend, and earnings quality.
        5. KEY RISKS: One critical income-statement red flag (or confirm strength if none).

        Output: One tight paragraph under 130 words. Lead with the most important insight.
        Be data-specific. Avoid generic filler.
    """).strip()

    prompt = (
        f"Income Statement Data:\n{data_block}{mda_block}\n\n"
        f"Instruction:\n{instruction}"
    )
    return prompt


def build_balance_sheet_prompt(
    sym: str,
    balance_data: Optional[Dict[str, Any]] = None,
    mda_section: Optional[str] = None,
) -> str:
    """Build FinRobot balance sheet analysis prompt.

    Args:
        sym: Ticker symbol.
        balance_data: Dict with keys: total_assets, total_liabilities, shareholders_equity,
                      current_ratio, quick_ratio, debt_to_equity, cash, long_term_debt.
        mda_section: Optional MD&A text.

    Returns:
        A structured LLM prompt string.
    """
    data_lines = [f"Company: {sym}"]
    if balance_data:
        for k, v in balance_data.items():
            data_lines.append(f"  {k}: {v}")
    else:
        data_lines.append("  [Balance sheet data unavailable — use known public financials]")

    data_block = "\n".join(data_lines)
    mda_block = f"\nMD&A excerpt:\n{mda_section.strip()}" if mda_section else ""

    instruction = dedent("""
        Analyze this company's balance sheet with a focus on:
        1. LIQUIDITY: Current ratio, quick ratio — can the company meet near-term obligations?
        2. SOLVENCY: Debt-to-equity, long-term debt burden vs. earnings power.
        3. ASSET QUALITY: Composition of assets (cash, receivables, inventory, intangibles).
        4. EQUITY POSITION: Retained earnings trajectory, buybacks, dilution risk.
        5. TREND: Note any YoY deterioration or strengthening vs. prior period.

        Output: One tight paragraph under 130 words. Be direct and data-specific.
    """).strip()

    prompt = (
        f"Balance Sheet Data:\n{data_block}{mda_block}\n\n"
        f"Instruction:\n{instruction}"
    )
    return prompt


def build_cash_flow_prompt(
    sym: str,
    cf_data: Optional[Dict[str, Any]] = None,
    mda_section: Optional[str] = None,
) -> str:
    """Build FinRobot cash flow statement analysis prompt.

    Args:
        sym: Ticker symbol.
        cf_data: Dict with keys: operating_cash_flow, investing_cash_flow,
                 financing_cash_flow, free_cash_flow, capex, fcf_yield_pct.
        mda_section: Optional MD&A text.

    Returns:
        A structured LLM prompt string.
    """
    data_lines = [f"Company: {sym}"]
    if cf_data:
        for k, v in cf_data.items():
            data_lines.append(f"  {k}: {v}")
    else:
        data_lines.append("  [Cash flow data unavailable — use known public financials]")

    data_block = "\n".join(data_lines)
    mda_block = f"\nMD&A excerpt:\n{mda_section.strip()}" if mda_section else ""

    instruction = dedent("""
        Evaluate this company's cash flow dynamics:
        1. OPERATING CF: Is the business generating real cash? Compare to net income (quality check).
        2. CAPEX & FCF: Is FCF growing? What is the CAPEX intensity (growth vs. maintenance)?
        3. INVESTING ACTIVITIES: Acquisitions, divestitures, R&D capitalization signals.
        4. FINANCING ACTIVITIES: Debt issuance/repayment, buybacks, dividends.
        5. SUSTAINABILITY: Can current cash generation fund growth without dilution?

        Output: One tight paragraph under 130 words. Be data-specific.
    """).strip()

    prompt = (
        f"Cash Flow Data:\n{data_block}{mda_block}\n\n"
        f"Instruction:\n{instruction}"
    )
    return prompt


def build_risk_assessment_prompt(
    sym: str,
    risk_factors: Optional[List[str]] = None,
    sector: Optional[str] = None,
) -> str:
    """Build FinRobot risk assessment prompt (adapted from ReportAnalysisUtils.get_risk_assessment).

    Args:
        sym: Ticker symbol.
        risk_factors: Optional list of known risk factor strings (from 10-K Item 1A or earnings call).
        sector: Industry/sector for contextual risk framing.

    Returns:
        A structured LLM prompt string.
    """
    sector_line = f"Sector: {sector}" if sector else ""
    if risk_factors:
        rf_block = "Known Risk Factors (from filings/calls):\n" + "\n".join(
            f"  - {r}" for r in risk_factors[:8]
        )
    else:
        rf_block = "[No explicit risk factors provided — derive from public knowledge of this company]"

    instruction = dedent("""
        Identify and assess the top 3 key risks for this company:

        For each risk, address:
        a) NATURE: What is the risk and why does it matter now?
        b) CYCLICALITY: How sensitive is this risk to economic cycles?
        c) QUANTIFICATION: Magnitude — how much could it impact earnings/stock?
        d) DOWNSIDE PROTECTION: What mitigants does the company have?

        Output: 3 clearly numbered risk assessments, each under 60 words. No bullet points within each.
        Be institutional-grade specific, not generic.
    """).strip()

    prompt = (
        f"Company: {sym}\n{sector_line}\n\n"
        f"{rf_block}\n\n"
        f"Instruction:\n{instruction}"
    )
    return prompt


def build_company_overview_prompt(
    sym: str,
    company_name: Optional[str] = None,
    sector: Optional[str] = None,
    description: Optional[str] = None,
) -> str:
    """Build FinRobot company description/overview prompt.

    Args:
        sym: Ticker symbol.
        company_name: Full company name.
        sector: Industry sector.
        description: Optional existing company description from yfinance info.

    Returns:
        A structured LLM prompt string.
    """
    name_line = company_name or sym
    sector_line = f"Sector: {sector}" if sector else ""
    desc_block = f"\nExisting Description:\n{description[:500]}" if description else ""

    instruction = dedent("""
        Write a concise institutional-grade company overview covering:
        1. BUSINESS MODEL: What it does, who its customers are, revenue model.
        2. COMPETITIVE MOAT: Core strengths and differentiation vs. peers.
        3. MARKET POSITION: Market share, end markets, key clients (blue-chip or not).
        4. CURRENT TRENDS: Industry tailwinds/headwinds impacting this company today.
        5. STRATEGIC INITIATIVES: Recent M&A, product launches, partnerships, or pivots.

        Output: One continuous paragraph under 130 words. Lead with the founding/business line.
        Format: "Founded in XXXX, [Company] is a [type] that..."
    """).strip()

    prompt = (
        f"Company: {name_line} ({sym})\n{sector_line}{desc_block}\n\n"
        f"Instruction:\n{instruction}"
    )
    return prompt


# ---------------------------------------------------------------------------
# Synthesis: aggregate multiple analyses into one committee verdict
# ---------------------------------------------------------------------------

def build_synthesis_prompt(
    sym: str,
    income_analysis: Optional[str] = None,
    balance_analysis: Optional[str] = None,
    cf_analysis: Optional[str] = None,
    risk_analysis: Optional[str] = None,
    overview: Optional[str] = None,
) -> str:
    """Build FinRobot synthesis prompt to combine all report analyses.

    Adapted from FinRobot's income_summarization pattern — extended to cover
    all five analysis dimensions.

    Args:
        sym: Ticker symbol.
        income_analysis: Output of income statement LLM analysis.
        balance_analysis: Output of balance sheet LLM analysis.
        cf_analysis: Output of cash flow LLM analysis.
        risk_analysis: Output of risk assessment LLM analysis.
        overview: Output of company overview LLM analysis.

    Returns:
        A synthesis prompt string.
    """
    sections = []
    if overview:
        sections.append(f"[Company Overview]\n{overview}")
    if income_analysis:
        sections.append(f"[Income Statement Analysis]\n{income_analysis}")
    if balance_analysis:
        sections.append(f"[Balance Sheet Analysis]\n{balance_analysis}")
    if cf_analysis:
        sections.append(f"[Cash Flow Analysis]\n{cf_analysis}")
    if risk_analysis:
        sections.append(f"[Risk Assessment]\n{risk_analysis}")

    if not sections:
        sections.append("[No prior analyses available — synthesize from public knowledge]")

    combined = "\n\n".join(sections)

    instruction = dedent("""
        Synthesize all the above analyses into ONE unified financial verdict for the debate agents.
        
        Structure your synthesis as:
        THESIS: [1-sentence bull or bear lean with conviction level]
        STRENGTHS: [2-3 most important financial positives]
        VULNERABILITIES: [2-3 most important financial risks]
        KEY METRIC TO WATCH: [single most important metric for the next quarter]
        VERDICT: [STRONG_BUY / BUY / NEUTRAL / SELL / STRONG_SELL with brief rationale]

        Be institutional-grade. Use specific numbers from the analyses above.
        Total output: under 160 words.
    """).strip()

    prompt = (
        f"Company: {sym}\n\n"
        f"Prior Analyses:\n{combined}\n\n"
        f"Instruction:\n{instruction}"
    )
    return prompt


# ---------------------------------------------------------------------------
# High-level orchestration: run full LLM-powered report analysis
# ---------------------------------------------------------------------------

def run_llm_report_analysis(
    sym: str,
    llm_manager,
    income_data: Optional[Dict[str, Any]] = None,
    balance_data: Optional[Dict[str, Any]] = None,
    cf_data: Optional[Dict[str, Any]] = None,
    risk_factors: Optional[List[str]] = None,
    sector: Optional[str] = None,
    company_name: Optional[str] = None,
    description: Optional[str] = None,
    provider: str = "groq",
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Run full FinRobot-style LLM financial report analysis pipeline.

    Calls LLMManager.generate() for each section prompt, then synthesizes.
    Returns all section analyses and final synthesis verdict.

    Args:
        sym: Ticker symbol.
        llm_manager: LLMManager class (not instance — uses class method generate).
        income_data: Dict of income statement metrics.
        balance_data: Dict of balance sheet metrics.
        cf_data: Dict of cash flow metrics.
        risk_factors: List of key risk factor strings.
        sector: Sector/industry string.
        company_name: Full company name.
        description: Existing description text.
        provider: LLM provider name ("groq", "gemini", "ollama").
        model: Specific model name (None = use provider default).

    Returns:
        Dict with keys:
            income_analysis, balance_analysis, cf_analysis, risk_analysis,
            overview, synthesis, raw_verdict (str)
    """
    results: Dict[str, Any] = {
        "income_analysis": None,
        "balance_analysis": None,
        "cf_analysis": None,
        "risk_analysis": None,
        "overview": None,
        "synthesis": None,
        "error": None,
    }

    def _call_llm(prompt: str, label: str) -> Optional[str]:
        try:
            resp = llm_manager.generate(
                prompt=prompt,
                system_prompt=(
                    "You are an institutional equity research analyst. "
                    "Analyze financial data and produce concise, data-driven insights. "
                    "Be specific with numbers. Avoid generic platitudes."
                ),
                preferred_provider=provider,
                model=model,
                symbol=sym,
                temperature=0.1,
                max_tokens=400,
                strict_llm=False,
                max_retries=2,
            )
            return resp.get("response", "").strip()
        except Exception as e:
            logger.warning(f"[FinRobotAnalyzer] {label} LLM call failed: {e}")
            return None

    # Run each section
    results["overview"] = _call_llm(
        build_company_overview_prompt(sym, company_name, sector, description), "Overview"
    )
    results["income_analysis"] = _call_llm(
        build_income_analysis_prompt(sym, income_data), "IncomeStmt"
    )
    results["balance_analysis"] = _call_llm(
        build_balance_sheet_prompt(sym, balance_data), "BalanceSheet"
    )
    results["cf_analysis"] = _call_llm(
        build_cash_flow_prompt(sym, cf_data), "CashFlow"
    )
    results["risk_analysis"] = _call_llm(
        build_risk_assessment_prompt(sym, risk_factors, sector), "RiskAssessment"
    )

    # Final synthesis
    synthesis_prompt = build_synthesis_prompt(
        sym=sym,
        income_analysis=results["income_analysis"],
        balance_analysis=results["balance_analysis"],
        cf_analysis=results["cf_analysis"],
        risk_analysis=results["risk_analysis"],
        overview=results["overview"],
    )
    results["synthesis"] = _call_llm(synthesis_prompt, "Synthesis")

    logger.info(f"[FinRobotAnalyzer] {sym}: report analysis complete. Synthesis: {str(results['synthesis'])[:120]}...")
    return results


def format_report_analysis_for_dossier(sym: str, analysis: Dict[str, Any]) -> str:
    """Format FinRobot report analysis output as a dossier block string."""
    lines = [f"[FINROBOT FINANCIAL REPORT ANALYSIS — {sym}]"]

    if analysis.get("overview"):
        lines.append(f"Company Overview: {analysis['overview'][:200]}")

    if analysis.get("income_analysis"):
        lines.append(f"Income Quality: {analysis['income_analysis'][:200]}")

    if analysis.get("balance_analysis"):
        lines.append(f"Balance Sheet: {analysis['balance_analysis'][:200]}")

    if analysis.get("cf_analysis"):
        lines.append(f"Cash Flow: {analysis['cf_analysis'][:200]}")

    if analysis.get("risk_analysis"):
        lines.append(f"Top Risks: {analysis['risk_analysis'][:200]}")

    if analysis.get("synthesis"):
        lines.append(f"\nFINROBOT SYNTHESIS VERDICT:\n{analysis['synthesis']}")

    return "\n".join(lines)
