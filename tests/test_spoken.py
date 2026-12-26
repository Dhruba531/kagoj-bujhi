"""What the voice gets. Every "heard" below is what a Bulbul voice really said before this step was added."""

import pytest

from app import sarvam
from app.paper import nfc, numbers_match, tidy
from app.spoken import spoken


@pytest.mark.parametrize("written, said", [
    ("ডিগ্রি ২য় বর্ষের পরীক্ষা", "ডিগ্রি দ্বিতীয় বর্ষের পরীক্ষা"),  # heard: দুইও বর্ষের
    ("১ম কিস্তি, ৩য় শ্রেণি, ৪র্থ তলা, ৬ষ্ঠ শ্রেণি", "প্রথম কিস্তি, তৃতীয় শ্রেণি, চতুর্থ তলা, ষষ্ঠ শ্রেণি"),  # heard: একম, তিনয়, চারর্থ, ছয়ষ্ঠ
    ("১লা জানুয়ারি ও ৪ঠা জুন", "পয়লা জানুয়ারি ও চৌঠা জুন"),  # heard: একলা, চারটা
    ("৫ই জুলাই, ২১শে ফেব্রুয়ারি", "৫ই জুলাই, ২১শে ফেব্রুয়ারি"),  # these were right
    ("১১ম, ২৩য়, ৫০০ম", "১১ম, ২৩য়, ৫০০ম"),
    ("১ মাস, ২ রাত, ৩ রাস্তা", "১ মাস, ২ রাত, ৩ রাস্তা"),
])
def test_first_second_third(written, said):
    assert spoken(written) == nfc(said)


@pytest.mark.parametrize("written, said", [
    ("সকাল ৯:৩০টায় আদালতে যেতে হবে।", "সকাল সাড়ে ৯টায় আদালতে যেতে হবে।"),  # heard: নয় ত্রিশটায়
    ("আজ রাত ৯:৩০ মিনিটে", "আজ রাত সাড়ে ৯টায়"),  # heard: নয়টা ত্রিশ মিনিট মিনিটে
    ("সকাল ১০:০০ টায় আসবেন।", "সকাল ১০টায় আসবেন।"),  # heard: দশটা টায়
    ("সকাল ৯.৩০ মিনিটে", "সকাল সাড়ে ৯টায়"),  # heard: নয় পয়েন্ট তিন শূন্য মিনিটে
    ("দুপুর ১:৩০টা থেকে ২:৩০টার মধ্যে", "দুপুর দেড়টা থেকে আড়াইটার মধ্যে"),
    ("৯:১৫টায়, ১১:৪৫টায়, ১২:৪৫", "সোয়া ৯টায়, পৌনে ১২টায়, পৌনে ১টা"),
    ("১০:২০ এ ট্রেন, ১০:২০টার আগে", "১০টা ২০ মিনিটে ট্রেন, ১০টা ২০ মিনিটের আগে"),
    ("১৭:০০ ঘটিকায়", "বিকেল ৫টায়"), ("০:৩০", "রাত সাড়ে ১২টা"),
    ("সকাল ১০:০০-১১:৩০টা", "সকাল ১০টা থেকে সাড়ে ১১টা"), ("সকাল ৯টা - বিকেল ৫টা", "সকাল ৯টা থেকে বিকেল ৫টা"),
])
def test_time(written, said):
    assert spoken(written) == nfc(said)


@pytest.mark.parametrize("text", ["অনুপাত ১:৩", "হিমোগ্লোবিন ১০.২০", "৯.৩০ টাকা", "রোল ৯.৩০", "সময় ২:৩০ ঘণ্টা", "ধারা ৯:৩০:১৫", "বাড়ি ২৩/বি",
                                  "ফোন ০১৭১২-৩৪৫৬৭৮", "হেল্পলাইন ০৯৬১২-০০০১৮৪", "১৬৫৮৭ নম্বরে ফোন করুন", "স্মারক ৪৬.০১.২৬০০", "৫-৭ দিন লাগবে",
                                  "৩,৪৫,৬০০ টাকা", "১৩/১৪/২০২৬", "www.bpdb.gov.bd", "হিসাবের শেষ ৪ সংখ্যা ৪৩২১", "মোট ৫০০ টাকা", "লিখিত", "নংপুর"])
def test_what_was_right_is_left_alone(text):
    assert spoken(text) == nfc(text)


@pytest.mark.parametrize("written, said", [
    ("২৬/১২/২৬ তারিখে আসতে হবে।", "২৬ ডিসেম্বর ২০২৬ তারিখে আসতে হবে।"),  # heard: ছাব্বিশ বাই বারো বাই ছাব্বিশ
    ("২১.০১.২০২৭ তারিখে", "২১ জানুয়ারি ২০২৭ তারিখে"), ("2027-01-05", "৫ জানুয়ারি ২০২৭"),
    ("১০-১৫ জানুয়ারির মধ্যে", "১০ থেকে ১৫ জানুয়ারির মধ্যে"),
    ("৩ মে ২০২৭ ইং তারিখে", "৩ মে ২০২৭ তারিখে"),
])
def test_date(written, said):
    assert spoken(written) == nfc(said)


@pytest.mark.parametrize("written, said", [
    ("৳১,২৫,০০০ জমা দিন।", "১,২৫,০০০ টাকা জমা দিন।"),  # heard: এক পঁচিশ হাজার
    ("৩,০১৭/- টাকা দিন।", "৩,০১৭ টাকা দিন।"), ("৫০,০০০/= জমা", "৫০,০০০ টাকা জমা"),  # heard: বাই, বাই ইকুয়ালস
    ("Tk. 940 দিন", "৯৪০ টাকা দিন"), ("৳ ৫০০/- টাকা", "৫০০ টাকা"), ("BDT 5 লাখ", "৫ লাখ টাকা"),
])
def test_money(written, said):
    assert spoken(written) == nfc(said)


@pytest.mark.parametrize("written, said", [
    ("মোঃ ইদ্রিস মিয়া, মো. করিম, মোছাঃ রহিমা", "মোহাম্মদ ইদ্রিস মিয়া, মোহাম্মদ করিম, মোসাম্মৎ রহিমা"),
    ("ডাঃ আয়েশা, ডা. হাসান, Dr. Karim, MD KARIM", "ডাক্তার আয়েশা, ডাক্তার হাসান, ডাক্তার Karim, মোহাম্মদ KARIM"),
    ("সুরমা গ্যাস লিঃ, বিল নং ৪৫", "সুরমা গ্যাস লিমিটেড, বিল নম্বর ৪৫"),
    ("সেভিংস এ/সি ••••৮৮৯০", "সেভিংস অ্যাকাউন্ট, শেষ ৪ সংখ্যা ৮৮৯০"),  # heard as if 8890 were the whole number
    ("শেষ ৪ সংখ্যা ••••৮৮৯০", "শেষ ৪ সংখ্যা ৮৮৯০"),
    ("৯৯৯ নম্বরে ফোন করুন। ৯৯৯ টাকা দিন।", "৯ ৯ ৯ নম্বরে ফোন করুন। ৯৯৯ টাকা দিন।"),
])
def test_short_forms(written, said):
    assert spoken(written) == nfc(said)


@pytest.mark.parametrize("written, shown", [
    ("সময় ১:৩০ পিএম।", "সময় দুপুর ১:৩০টা।"), ("9:00 AM থেকে 5 PM পর্যন্ত", "সকাল ৯টা থেকে বিকেল ৫টা পর্যন্ত"),
    ("সকাল ৯:৩০ এএম-এ", "সকাল ৯:৩০টায়"), ("১২ পিএম, ১২ এএম", "দুপুর ১২টা, রাত ১২টা"), ("কক্ষ ৩, এ এম রহমান", "কক্ষ ৩, এ এম রহমান"), ("২ এমবি", "২ এমবি"),
])
def test_am_and_pm_in_bangla_on_the_screen(written, shown):
    assert tidy(written) == nfc(shown)


def test_the_clock_still_matches_the_paper():
    assert numbers_match(tidy("পরীক্ষা ১:৩০ পিএম-এ"), ["Time: 1:30 PM"])
    assert not numbers_match(tidy("পরীক্ষা ২:৩০ পিএম-এ"), ["Time: 1:30 PM"])


def test_every_voice_gets_it(monkeypatch):
    said = []
    monkeypatch.delenv("TTS_MODEL", raising=False)
    monkeypatch.setattr(sarvam, "_say", lambda text, *a, **k: said.append(text) or b"x")
    sarvam.speak("২য় বর্ষ")
    monkeypatch.setenv("TTS_MODEL", "new-voice:test")
    sarvam.speak("২য় বর্ষ")
    assert said == [nfc("দ্বিতীয় বর্ষ")] * 2
