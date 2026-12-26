"""Render the made-up sample papers to JPG. Needs Google Chrome.  uv run --with pillow scripts/make_samples.py
Every name, number and organisation here is invented."""

import subprocess
import tempfile
from pathlib import Path

from PIL import Image

OUT = Path(__file__).parent.parent / "app/static/samples"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CSS = """<meta charset=utf-8><style>
body{margin:0;background:#fdfcf8}
.p{position:relative;width:900px;height:1240px;box-sizing:border-box;padding:60px 74px;border-top:14px solid COLOUR;
font:23px/1.6 'Times New Roman','Bangla MN',serif;color:#1c1c1c}
h1{font-size:35px;margin:0;text-align:center;color:COLOUR}.c{text-align:center}.r{text-align:right}
hr{border:0;border-top:3px double COLOUR;margin:18px 0}
table{width:100%;border-collapse:collapse;margin:18px 0}td,th{border:1px solid #777;padding:7px 12px;text-align:left}th{background:#0000000d}
.s{margin-top:74px;position:relative}.s svg{position:absolute;top:-56px;width:150px}.r svg{right:0}
.stamp{position:absolute;right:96px;bottom:120px;width:150px;height:150px;box-sizing:border-box;border:5px double COLOUR;border-radius:50%;
color:COLOUR;font:bold 32px/138px 'Bangla MN',serif;text-align:center;transform:rotate(-14deg);opacity:.55}
.l .stamp{right:auto;left:110px}
.f{position:absolute;bottom:26px;left:0;right:0;text-align:center;font-size:15px;color:#777}
</style><div class="p SIDE">BODY<div class=stamp>নমুনা</div><div class=f>SAMPLE / নমুনা: made-up paper for a software demo</div></div>"""
SIGNATURE = """<svg viewBox="0 0 150 60" fill="none" stroke="#1d3a8a" stroke-width="2.4" stroke-linecap="round"><path d="PATH"/></svg>"""
SIGNATURES = ["M6 42c14-34 26-38 24-14s-16 26-8 8 22-24 24-8 8 10 14-4 10 14 18 4 8-12 14 0 26 2 50-14",
              "M8 30c20-26 34-22 20 4s-10 20 8 2 18-20 16-4 10 12 18-2 12 12 22 0 20-10 48-6M20 50c40-8 80-10 112-8"]
COLOURS = {"bank_notice_en": "#0b5a6b", "hospital_bill_en": "#a3262f", "school_notice_en": "#8a5a00",
           "electricity_bill_bn": "#b5480f", "land_notice_bn": "#234f2f", "scam_letter_bn": "#6a1b7a"}

PAPERS = {
"bank_notice_en": """<h1>Shapla Commercial Bank PLC</h1><p class=c>Mirpur Branch, Section 10, Dhaka 1216</p><hr>
<p>Ref: SCB/MIR/KYC/2026/1184<br>Date: 20 December 2026</p>
<p>To<br>Mrs. Rahima Khatun<br>Savings Account No: 1184302975561</p>
<p><b>Subject: Notice for mandatory updating of KYC information</b></p>
<p>Dear Customer,</p>
<p>Upon periodic review it has been observed that the Know Your Customer (KYC) particulars maintained against the captioned account are incomplete. You are hereby requested to submit the following documents at Mirpur Branch on or before 15 January 2027.</p>
<p>1. Photocopy of National ID card (original to be shown)<br>2. Two recent passport size photographs<br>3. A recent utility bill as proof of address</p>
<p>Failing compliance within the stipulated date, transactions in the account shall be suspended without further intimation. No fee is payable for this service.</p>
<p>For any query please call 09612-000184 during banking hours. The Bank never asks for your PIN or OTP.</p>
<p class=s>Branch Manager<br>Mirpur Branch</p>""",

"hospital_bill_en": """<h1>Nirmol General Hospital</h1><p class=c>Zindabazar, Sylhet. Phone: 0821-000456</p><hr>
<p>Bill No: NGH-26-77120 <br>Date: 22/12/2026<br>Patient: Abdul Karim, Age 63<br>Ward: Male Medicine, Bed 14</p>
<p><b>INTERIM INPATIENT BILL</b></p>
<table><tr><th>Description<th>Amount (Tk)<tr><td>Bed charge (4 days)<td>6,000<tr><td>Consultation fees<td>4,500<tr><td>Laboratory investigations<td>8,350<tr><td>Medicine and consumables<td>7,600<tr><td><b>Gross total</b><td><b>26,450</b><tr><td>Advance received<td>10,000<tr><td><b>Net payable</b><td><b>16,450</b></table>
<p>The outstanding amount is to be settled at the Cash Counter, Ground Floor, by 24/12/2026, 5:00 PM. Discharge certificate will be issued upon clearance of dues.</p>
<p>Applications for poor patient fund assistance may be submitted to the Social Welfare Desk, Room 105.</p>
<p class=s>Accounts Officer</p>""",

"school_notice_en": """<h1>Surjomukhi Model School</h1><p class=c>Kazir Dewri, Chattogram</p><hr>
<p>Memo: SMS/Admin/2026/212<br>Date: 21 December 2026</p><p class=c><b>NOTICE</b></p>
<p>All guardians are hereby notified that re-admission of existing students for the academic session 2027 shall commence on 27 December 2026 and conclude on 7 January 2027.</p>
<table><tr><th>Class<th>Re-admission fee (Tk)<tr><td>One to Five<td>3,200<tr><td>Six to Eight<td>4,100<tr><td>Nine to Ten<td>4,800</table>
<p>Fees are to be deposited at the school office between 9:00 AM and 1:00 PM. A late fee of Tk 300 shall be applicable after the last date. Seats not renewed by 14 January 2027 will be treated as vacant.</p>
<p>The original progress report must be presented at the time of re-admission. Contact: 01700-000212 (school office).</p>
<p class=s>Head Teacher</p>""",

"electricity_bill_bn": """<h1>আলোক বিদ্যুৎ বিতরণ কোম্পানি লিমিটেড</h1><p class=c>বিক্রয় ও বিতরণ বিভাগ, রাজশাহী</p><hr>
<p class=c><b>বিদ্যুৎ বিল: নভেম্বর ২০২৬</b></p>
<p>গ্রাহকের নাম: মোঃ সোলায়মান আলী<br>গ্রাহক নম্বর: ৪৪০১৮৮২<br>মিটার নম্বর: ৭৭১২০৯৪৩৫১৬<br>বিল ইস্যুর তারিখ: ১০/১২/২০২৬</p>
<table><tr><th>বিবরণ<th>টাকা<tr><td>ব্যবহৃত বিদ্যুৎ (২১৫ ইউনিট)<td>১,৫৪২<tr><td>ডিমান্ড চার্জ<td>৮৪<tr><td>ভ্যাট<td>৮১<tr><td>পূর্বের বকেয়া<td>১,৩১০<tr><td><b>সর্বমোট প্রদেয়</b><td><b>৩,০১৭</b></table>
<p>বিল পরিশোধের শেষ তারিখ: ৩১/১২/২০২৬। নির্ধারিত তারিখের পর বিলম্ব মাশুলসহ মোট ৩,১৬৮ টাকা প্রদেয় হইবে।</p>
<p>দুই মাসের অধিক বকেয়া থাকায় ১০/০১/২০২৭ তারিখের মধ্যে সমুদয় বকেয়া পরিশোধ না করিলে বিনা নোটিশে সংযোগ বিচ্ছিন্ন করা হইবে।</p>
<p>যেকোনো অনুমোদিত ব্যাংকের শাখায় বিল পরিশোধ করা যাইবে। অভিযোগ: ০৭২১-০০০৩৩৩</p>""",

"land_notice_bn": """<p class=c>গণপ্রজাতন্ত্রী বাংলাদেশ সরকার (নমুনা)</p><h1>সহকারী কমিশনার (ভূমি)-এর কার্যালয়</h1><p class=c>কমলপুর উপজেলা</p><hr>
<p>নামজারি মামলা নং: ২১৪৫/২০২৬-২৭<br>তারিখ: ১৭/১২/২০২৬</p><p class=c><b>শুনানির নোটিশ</b></p>
<p>প্রতি: জনাব আব্দুল মান্নান, গ্রাম: উত্তরপাড়া, ডাকঘর: কমলপুর।</p>
<p>এতদ্বারা আপনাকে জানানো যাইতেছে যে, মৌজা কমলপুর, খতিয়ান নং ৩১২, দাগ নং ১০৪৫, জমির পরিমাণ ১২ শতাংশ সংক্রান্ত নামজারি আবেদনের শুনানি আগামী ১২/০১/২০২৭ তারিখ সকাল ১০:৩০ ঘটিকায় নিম্নস্বাক্ষরকারীর কার্যালয়ে অনুষ্ঠিত হইবে।</p>
<p>উক্ত তারিখে মূল দলিল, সর্বশেষ খতিয়ানের কপি, হালনাগাদ ভূমি উন্নয়ন করের রশিদ এবং জাতীয় পরিচয়পত্রসহ স্বয়ং অথবা উপযুক্ত প্রতিনিধির মাধ্যমে হাজির হওয়ার জন্য অনুরোধ করা হইল।</p>
<p>ধার্য তারিখে অনুপস্থিত থাকিলে একতরফাভাবে মামলাটি নিষ্পত্তি করা হইবে।</p>
<p class="s r">সহকারী কমিশনার (ভূমি)<br>কমলপুর</p>""",

"scam_letter_bn": """<h1>ডিজিটাল পুরস্কার বিতরণ কেন্দ্র</h1><p class=c>প্রধান কার্যালয়, ঢাকা</p><hr>
<p>তারিখ: ২২/১২/২০২৬</p><p><b>বিষয়: ২৫,০০,০০০ টাকা পুরস্কার প্রাপ্তির চূড়ান্ত নোটিশ</b></p>
<p>সম্মানিত গ্রাহক,</p>
<p>অভিনন্দন! আপনার মোবাইল নম্বরটি লটারির মাধ্যমে ২৫,০০,০০০ (পঁচিশ লক্ষ) টাকা পুরস্কারের জন্য নির্বাচিত হইয়াছে।</p>
<p>পুরস্কারের অর্থ গ্রহণের জন্য প্রসেসিং ফি বাবদ ৮,৫০০ টাকা আজকের মধ্যে বিকাশ নম্বর ০১৭০০-০০০৯৯৯ এ সেন্ড মানি করুন।</p>
<p>ফি পাঠানোর পর আপনার বিকাশ পিন ও মোবাইলে আসা ওটিপি নম্বর আমাদের প্রতিনিধিকে জানান।</p>
<p>২৪ ঘণ্টার মধ্যে ফি পরিশোধ না করিলে পুরস্কার বাতিল হইবে এবং আপনার বিরুদ্ধে আইনানুগ ব্যবস্থা গ্রহণ করা হইবে। বিষয়টি গোপন রাখুন।</p>
<p class=s>পরিচালক<br>পুরস্কার বিভাগ</p>""",
}

OUT.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
    for i, (name, body) in enumerate(PAPERS.items()):
        page, png = Path(tmp, name + ".html"), Path(tmp, name + ".png")
        signature = SIGNATURE.replace("PATH", SIGNATURES[i % 2])
        for mark in ("<p class=s>", '<p class="s r">'):
            body = body.replace(mark, mark + signature)
        look = CSS.replace("COLOUR", COLOURS[name]).replace("SIDE", "l" if '"s r"' in body else "")
        page.write_text(look.replace("BODY", body), encoding="utf-8")
        subprocess.run([CHROME, "--headless=new", "--hide-scrollbars", f"--user-data-dir={tmp}/chrome",
                        "--force-device-scale-factor=1.6", "--window-size=900,1254", f"--screenshot={png}", str(page)],
                       check=True, capture_output=True, timeout=60)
        picture = Image.open(png).convert("RGB")
        picture.save(OUT / f"{name}.jpg", quality=84)
        picture.thumbnail((560, 800))
        picture.save(OUT / f"{name}.small.jpg", quality=80)  # for the first screen
        print(name, picture.size)
