import streamlit as st
import pdfplumber
import re
from datetime import datetime, timedelta
from collections import Counter, defaultdict
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# Set page config
st.set_page_config(page_title="🔍 PDF Transaction Finder", layout="wide")
st.title("🔍 Search for Specific Transaction Amount in Bank Statements")

# === Inject custom CSS for styling ===
st.markdown("""
    <style>
        .dataframe-container {
            max-width: 100% !important;
            overflow-x: auto;
        }
        .stDataFrame table {
            font-size: 16px !important;
            border-collapse: collapse !important;
            border: 3px solid #333 !important;
        }
        .stDataFrame th, .stDataFrame td {
            border: 2px solid #444 !important;
            padding: 10px !important;
        }
    </style>
""", unsafe_allow_html=True)

# === Sidebar UI ===
with st.sidebar:
    uploaded_files = st.file_uploader("📂 Upload PDF bank statements", type="pdf", accept_multiple_files=True)
    search_amount = st.text_input("💵 Transaction amount to search (e.g., 1,500):")
    date_filter = st.text_input("📅 Date filter (e.g., Apr 04):")
    date_range = st.number_input("📏 Date range (+/- days)", min_value=0, max_value=30, value=0, step=1)
    show_all = st.checkbox("📋 Show All Extracted Transactions", value=False)

# === Normalize condensed dates like May14 → May 14 ===
def normalize_dates_in_line(text):
    return re.sub(r'\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(\d{1,2})\b', r'\1 \2', text)

# === Try to parse a variety of date formats ===
def try_parse_date(text):
    for fmt in ("%b %d", "%b %d, %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None

# === Extract date from a line using regex ===
def extract_date_from_line(line):
    line = normalize_dates_in_line(line)
    match = re.search(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* ?\d{1,2}(?:,\s*\d{4})?|\b\d{4}-\d{2}-\d{2}", line)
    return match.group(0) if match else None

# === Detect files with no text or no transaction-like numbers ===
def detect_non_transaction_pdfs(files):
    problematic_files = []
    amount_pattern = re.compile(r"\b\$?\d{1,3}(?:,\d{3})*(?:\.\d{2})\b")

    for file in files:
        has_text = False
        has_amount = False

        with pdfplumber.open(file) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    has_text = True
                    if amount_pattern.search(text):
                        has_amount = True
                        break

        if not has_text or not has_amount:
            problematic_files.append(file.name)

    return problematic_files

# === Extract all lines from PDF with amount check ===
def extract_all_lines(file):
    lines_with_amount = []
    amount_pattern = re.compile(r"\b\$?\d{1,3}(?:,\d{3})*(?:\.\d{2})\b")

    with pdfplumber.open(file) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if not text:
                continue
            lines = text.splitlines()
            for idx, line in enumerate(lines):
                stripped = normalize_dates_in_line(line.strip())
                if amount_pattern.search(stripped):
                    date = extract_date_from_line(stripped)
                    if not date:
                        for i in range(idx - 1, -1, -1):
                            date_above = extract_date_from_line(normalize_dates_in_line(lines[i].strip()))
                            if date_above:
                                date = date_above
                                break
                    final_line = f"{date} | {stripped}" if date else stripped
                    lines_with_amount.append({
                        "File": file.name,
                        "Line": final_line
                    })
    return lines_with_amount

# === Extract lines matching the input amount ===
def extract_lines_matching_amount(file, amount_str):
    matches = []
    with pdfplumber.open(file) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if not text:
                continue
            lines = text.splitlines()
            for idx, line in enumerate(lines):
                stripped_line = normalize_dates_in_line(line.strip())
                if amount_str in stripped_line:
                    date_in_line = extract_date_from_line(stripped_line)
                    if date_in_line:
                        final_line = stripped_line
                    else:
                        closest_date = ""
                        for i in range(idx - 1, -1, -1):
                            above_line = normalize_dates_in_line(lines[i].strip())
                            date_above = extract_date_from_line(above_line)
                            if date_above:
                                closest_date = date_above
                                break
                        final_line = f"{closest_date} | {stripped_line}" if closest_date else stripped_line
                    matches.append({
                        "File": file.name,
                        "Line": final_line
                    })
    return matches

# === Detect bad PDFs early ===
if uploaded_files:
    flagged_files = detect_non_transaction_pdfs(uploaded_files)
    if flagged_files:
        st.warning("🛠️ **REQUIRED MANUAL INSPECTION:** These file(s) may be scanned images or contain no recognizable transaction amount:\n\n" +
                   "\n".join(f"- {name}" for name in flagged_files))

# === Show all lines with transaction amounts ===
all_raw_lines = []
if uploaded_files:
    for file in uploaded_files:
        all_raw_lines.extend(extract_all_lines(file))

    if show_all:
        st.markdown("### 📋 All Extracted Transactions (Before Filter)")
        if all_raw_lines:
            st.dataframe(all_raw_lines, use_container_width=True)
        else:
            st.info("No recognizable transaction lines found.")
            
        # === Group amounts by file into bins ===
        amount_bins = list(range(1000, 11000, 1000))  # 1000 to 10000
        file_amount_counts = defaultdict(lambda: Counter())

        amount_pattern = re.compile(r"\$?(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)")

        for item in all_raw_lines:
            file_name = item["File"]
            line = item["Line"]
            match = amount_pattern.search(line)
            if match:
                # Clean and parse amount
                amount = float(match.group(1).replace(",", ""))
                # Find bin
                for bin_value in amount_bins:
                    if amount <= bin_value:
                        file_amount_counts[file_name][bin_value] += 1
                        break

        if file_amount_counts:
            fig, ax = plt.subplots(figsize=(10,12))  # taller for better spacing

            num_files = len(file_amount_counts)
            bar_height = 0.8 / num_files
            y_positions = np.arange(len(amount_bins))

            for idx, (file_name, counts) in enumerate(file_amount_counts.items()):
                widths = [counts.get(bin_value, 0) for bin_value in amount_bins]
                ax.barh(
                    y_positions + idx * bar_height,
                    widths,
                    height=bar_height,
                    label=file_name
                )

            # Labels & styling
            ax.set_ylabel("Transaction Amount (≤ bin)")
            ax.set_xlabel("Number of Transactions")
            ax.set_title("Transactions by Amount Bin per File (before any filter)")
            ax.set_yticks(y_positions + bar_height * (num_files - 1) / 2)
            ax.set_yticklabels([f"${b:,}" for b in amount_bins])
            ax.legend(title="File Name")
            ax.grid(axis='x', linestyle='--', alpha=0.7)
            st.pyplot(fig)    

# === Main logic for searching input amount ===
if search_amount and uploaded_files:
    st.subheader("🔍 Matching Lines Found")
    all_matches = []
    for file in uploaded_files:
        all_matches.extend(extract_lines_matching_amount(file, search_amount))

    # === Date filtering logic ===
    if date_filter and date_range > 0:
        try:
            base_date = try_parse_date(normalize_dates_in_line(date_filter))
            if base_date is None:
                st.warning("⚠️ Could not parse your input date filter.")
            else:
                lower = base_date - timedelta(days=date_range)
                upper = base_date + timedelta(days=date_range)
                filtered_matches = []
                for m in all_matches:
                    line_date_str = extract_date_from_line(m["Line"])
                    parsed_date = try_parse_date(line_date_str) if line_date_str else None
                    if parsed_date and lower <= parsed_date <= upper:
                        filtered_matches.append(m)
        except Exception as e:
            st.error(f"Error during date range filtering: {e}")
            filtered_matches = []
    elif date_filter:
        normalized_filter = normalize_dates_in_line(date_filter).lower()
        filtered_matches = [m for m in all_matches if normalized_filter in m["Line"].lower()]
    else:
        filtered_matches = all_matches

    # === Deduplicate
    unique_matches = []
    seen = set()
    for m in filtered_matches:
        key = (m["File"], m["Line"])
        if key not in seen:
            seen.add(key)
            unique_matches.append(m)

    # === Show filtered results
    if unique_matches:
        st.markdown("### ✅ Filtered Matching Transactions")

        # Add date column
        for m in unique_matches:
            date_str = extract_date_from_line(m["Line"])
            m["Date"] = date_str if date_str else ""

        df_display = pd.DataFrame(unique_matches)
        st.dataframe(df_display, use_container_width=True)

        # === Download CSV button ===
        import pandas as pd
        df_download = df_display  # same DataFrame with Date column

        # Build filename according to your rule
        if date_filter:
            filename = f"List of ${search_amount} transactions in {date_filter} +- {date_range}.csv"
        else:
            filename = f"List of ${search_amount} transactions.csv"

        # Create download button
        st.download_button(
            label="📥 Download CSV",
            data=df_download.to_csv(index=False),
            file_name=filename.replace(" ", "_"),
            mime="text/csv"
        )
    

        # === Grouped bar chart by file, split per month ===
        file_month_counts = defaultdict(lambda: Counter())
        for item in unique_matches:
            date_str = extract_date_from_line(item["Line"])
            parsed_date = try_parse_date(date_str) if date_str else None
            if parsed_date:
                file_month_counts[item["File"]][parsed_date.month] += 1
        
        if file_month_counts:
            # Get all months that have transactions
            months_present = set()
            for item in unique_matches:
                date_str = extract_date_from_line(item["Line"])
                if date_str:
                    parsed_date = try_parse_date(date_str)
                    if parsed_date:
                        months_present.add(parsed_date.month)
            months_present = sorted(months_present)
        
            file_names = list(file_month_counts.keys())
            num_files = len(file_names)
            bar_height = 0.8 / num_files  # bar height per file per day
        
            for month_num in months_present:
                # Build a data structure: day -> file -> count
                day_file_counts = defaultdict(lambda: defaultdict(int))
        
                # Fill day_file_counts from unique_matches for this month
                for item in unique_matches:
                    date_str = extract_date_from_line(item["Line"])
                    parsed_date = try_parse_date(date_str) if date_str else None
                    if parsed_date and parsed_date.month == month_num:
                        day = parsed_date.day
                        file = item["File"]
                        day_file_counts[day][file] += 1
        
                days_present = sorted(day_file_counts.keys())
        
                fig, ax = plt.subplots(figsize=(10, 6))
        
                y_positions = np.arange(len(days_present))
                
                # For stacked/grouped horizontal bars, plot bars per file stacked by offset
                # We'll plot grouped bars side by side per day
                for idx_file, file_name in enumerate(file_names):
                    counts = [day_file_counts[day].get(file_name, 0) for day in days_present]
                    # offset bars vertically within each day position
                    bar_positions = y_positions - 0.4 + idx_file * bar_height + bar_height / 2
                    
                    ax.barh(
                        bar_positions,
                        counts,
                        height=bar_height,
                        label=file_name,
                        align='center'
                    )
        
                ax.set_yticks([])
                ax.set_yticklabels([])
                ax.set_xlabel("Number of Transactions")
                ax.set_title(f"Transactions by Day for {datetime(1900, month_num, 1).strftime('%B')}")
        
                max_count = 0
                for counts_list in day_file_counts.values():
                    max_count = max(max_count, max(counts_list.values(), default=0))
                ax.set_xticks(np.arange(0, max_count + 1, 1))
                ax.grid(axis='x', linestyle='--', alpha=0.7)
        
                # Legend for files
                ax.legend(title="File Name", fontsize=8, title_fontsize=9)
        
                st.pyplot(fig)
        
    else:
        st.warning(f"No matching lines found for amount: {search_amount}" +
                   (f" and around date: {date_filter}" if date_filter else ""))

elif search_amount and not uploaded_files:
    st.info("Please upload at least one PDF file to begin.")

elif uploaded_files and not search_amount:
    st.markdown("---")
    st.info("⬆️ All extracted transactions with amounts are shown above. Enter an amount to begin filtering.")
