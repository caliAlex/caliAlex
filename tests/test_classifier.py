import email
import unittest

from spam_filter.classifier import classify, load_rules

RULES = load_rules()
RULES["_self_address"] = "mericali916@aol.com"
# Domains the inbox has seen before (built from real mail at run time); legit senders below.
T = RULES["threshold"]


def mk(frm, subject, body="", reply_to=None, auth=None):
    raw = f"From: {frm}\nTo: someone@aol.com\nSubject: {subject}\n"
    if reply_to:
        raw += f"Reply-To: {reply_to}\n"
    if auth:
        raw += f"Authentication-Results: {auth}\n"
    raw += "Content-Type: text/html\n\n" + body
    return email.message_from_string(raw)


# The five emails from the screenshots. Blocklist is disabled for these so
# the heuristics alone must catch them (catches look-alikes from new domains).
SCREENSHOT_SPAM = [
    mk('"Debt Relief Services" <m.adorme@wiselivingspace.com>',
       "You re eligible for credit card debt relief",
       "<p>Get rid of HUGE credit card debt for just $438/mo</p>"
       "<a href='https://evil.example/x'>Calculate your payment</a>"),
    mk('"Expirati0n_Alert" <TEFORTHISNEWBEGINNINGRIGHTNOW@actionspeakslouderthanwords.brittenscythe.com>',
       "Paramount+ subscription",
       "Your subscription has expired. Dear Member, as a valued member of our loyalty program "
       "you are eligible to renew... Renew Your Subscription Here"),
    mk('"Milestone Card Application Team" <email@shortflowcapital.org>',
       "Your New Credit Card",
       "Get a $1,000 credit limit from Milestone Mastercard. Apply Now. No Security Deposit"),
    mk('"Arthritis" <CaelanThornby@foodback-yard.org>',
       "Open box flat - 50% off this Electric Box Cutter",
       "CLAIM YOUR 50% OFF DISCOUNT TODAY! Limited time offer"),
    mk('"Indigo Mastercard" <Bottoms+Tops@lendingfuture-compass.org>',
       "Your $1000 Credit Opportunity",
       "GET A GUARANTEED $1,000 CREDIT LIMIT IF APPROVED"),
]

# Round 2: the next batch that slipped through. Sender domains for the first
# three weren't visible in the screenshots, so ordinary-looking ones are used.
SCREENSHOT_SPAM_2 = [
    mk('"StateFa r mSaving" <offers@brightleafmail.com>',
       "Your Vehicle Qualify for extra saving",
       "Discover helpful updates and new information. Explore useful details."),
    mk('"Tivano_Affiliates" <news@tivanodeals.com>',
       "50%  Off  Today  Only\u2014Upgrade  to  a  Safer,  Smarter  Home", ""),
    mk('"Jacuzzi Bath Remodel Team" <team@homeprorenew.com>',
       "Upgrade   Your   Bathroom   With   Effortless   Style", "Click here to learn more.."),
    mk('"Your 4-in-1 Bedroom Boost" <editors@purecurehealthcov-er.info>',
       "Feel Confident Again",
       "Speed. Strength. Stamina. Fast-acting, clinician-prescribed, delivered discreetly. "
       "SEE IF YOU QUALIFY"),
    mk('"HealthCare.com Health Insurance." <enroll@coverwisemail.com>',
       "Health Insurance Open Enrollment Period Has Started - Ends 1/15/27.",
       "Open Enrollment closes January 15. See if I'm Eligible. Plans after tax credits."),
    mk('"Your Wellness Guide" <koladikas@hod.ergsweet.net>',
       "Your Body",
       "Quick test. Did you crash around 3pm? A doctor explains how to eliminate it. "
       "Watch the video here. Two drops under the tongue."),
]

# Round 3.
SCREENSHOT_SPAM_3 = [
    mk('"UnitedHealthcare" <CrimsonHarbor@motorcycle-magnify.com>', "UnitedHealthcare Black Friday Surprise",
       "Special Survey. Exclusive Offer. Complete the survey and get a 100% discount code. Start the survey now"),
    mk('"Night__Vision -- Pro Team" <hello@cartzoomworld.info>', "See - the road at night - with your eyes__wide open",
       "Introducing Night Vision Glasses. 50% off. Drive with confidence"),
    mk('"Ethos Team Affiliate" <GO-Giltch@onlineecreditap-provals.info>', "Ethos Life Insurance for your loved ones",
       "Skip the line. Life insurance for every budget. No medical exams. Same-day coverage. See my rates"),
    mk('"Globe Life | Insurance Details" <emails@creditbuildmadeeasy.com>', "Get   $   100,000   Life   Insurance   For   $1",
       "Click here. Get a FREE Quote in seconds. No medical exam. No waiting period. Fast approval process."),
]

# Round 4.
SCREENSHOT_SPAM_4 = [
    mk('"Provide Auto Insurance" <jkrsstakh@cornerstonetesting.com>', "Important Information About Your Insurance",
       "Let's Drop Your Rate! Request the best carrier quotes in your area for savings up to 50% on Car Insurance."),
    mk('"Direct Meds GLP-1 Affiliate" <RABIN@productdiscovery-hub.info>', "Diets Aren't Failing You",
       "GLP-1 medications. Weight loss. Semaglutide and Tirzepatide. Take Your Online Assessment"),
    mk('"Credit Card Alert" <jkrsstakh@cornerstonetesting.com>', "Balance Transfer Card 2027",
       "Take advantage of this offer - learn how to apply now. 0% intro APR. 5% cash back."),
    mk('"Payment Declined" <edpleiroumh@bartiancreative.com>', "Final Warning: Your Payment Was Declined", "=20"),
]

# Round 5 (none of these domains are blocklisted: they must be caught by the generic rules).
SCREENSHOT_SPAM_5 = [
    mk('"shopperopinionpanel" <qeffowyvk@atdserve.com>', "Explore your Costco YETI Wagon offer:2",
       "Black Friday customer survey. Share your Costco shopping experience and get a special offer. Take the survey now"),
    mk('"mericali916" <qeffowyvk@atdserve.com>', "Your prime membership has expired",
       "Your membership has expired. Dear Member, your Prime subscription expired TODAY. Personal verification key. Confirm"),
    mk('"The wvramuse" <chikolasa@goj.wvramuse.com>', "wvramuse",
       "Two Voices. Do you ever finish a walk and feel like you got more done?"),
    mk('"Ultrasound for Brain?" <CrimsonWillow@kenyonsimpson.net>', "US Researchers Plan Discussion on Ultrasound",
       "Federal medical device officials have scheduled a public workshop."),
    mk('"Fisher Retirement Insight" <gallery@studio.artisticdog.com>', "The Definitive Guide to Retirement Income",
       "Is your comfortable retirement guaranteed? Get your FREE guide. You are not committed to anything"),
    mk('"GEIC0" <postmail@zyeagency.com>', "Important - Action Required",
       "Rates are changing fast - secure your updated quote today. You may qualify. Choose your current provider"),
    mk('"GEIC O \u00aeBlueRoad" <hjzdj@tgtdyghz.lifeblood-knives.com>', "Your Auto Insurance Offer Is Waiting",
       "Congratulations! You've been selected for an exclusive insurance offer."),
]

# Round 6.
SCREENSHOT_SPAM_6 = [
    mk('"T-Mobile\u00aeConnected5G" <yugcfbhjfd@jdbhnf.nbcemit.org>', "Ready for faster internet?",
       "Still paying $80+ for internet? T-Mobile 5G Home Internet for as low as $35/mo. Limited time offer ends soon!"),
    mk('"Deeply Cleansed lungs" <PROVETHATYOUONCEFOUGHTANDSUR@listenmorethanyouspeak.borealisraoul.com>',
       "BREATHE: hidden knowledge", "URGENT: toxic sludge. The Vick Trick. Click here to watch."),
]

# Round 7: broken sender line that normal parsers can't read at all.
SCREENSHOT_SPAM_7 = [
    mk('"" Insanely _ Cool || Gifts" <MAILLING@producttrendon.com>', "31 || Insanely Cool Gifts - Buy Now...",
       "<p>A little weird. Pretty cool. These gifts are worth a look. See the Gift Ideas</p>"),
    mk('""" Insanely _ Cool || Gifts" <MAILLING@producttrendon.com>', "31 || Insanely Cool Gifts - Buy Now...",
       "<p>A little weird. Pretty cool.</p>"),
]

# Round 8.
SCREENSHOT_SPAM_8 = [
    mk('"USALOANSTODAY" <otre.avantage.privi@ilegi.newarkusia.com>', "HOW MUCH DO YOU WANT TO BORROW? ckhpd",
       "A simple and fast online form to submit a request. How Much Do You Want To Borrow? $100 - $1000"),
]

# Round 9: sender name and subject written in small-capital look-alike letters.
SCREENSHOT_SPAM_9 = [
    mk('"M\u1d0f\u0274\u1d07\u028f S\u1d0f\u029f\u1d1c\u1d1b\u026a\u1d0f\u0274\ua731" <vacancy.staffing@care.memphislinseed.co.uk>',
       "C\u029c\u1d07\u1d04\u1d0b \u028f\u1d0f\u1d1c\u0280 \u1d0f\u1d18\u1d1b\u026a\u1d0f\u0274\ua731", "<img src='x'>"),
]

# Round 10.
SCREENSHOT_SPAM_10 = [
    mk('"Direct Meds Care" <sportsman@bodycarebalances.com>', "GLP-1 that works, even in winter",
       "GLP-1 medications. A licensed provider decides. $150 off your first order. See if you qualify. P.S. This is a paid promotion."),
    mk('"FORTIVA CASHBACK REWARDS." <Roof@roofoutdoororigins.com>', "Upgrade Your Wallet: FORTIVA_MASTERCARD",
       "<img src='x'>"),
    mk('"[5G]" <sandgro@dtbemail.com>', "Cancel cable: Try 5G Home Internet", "<img src='x'>"),
]

# Round 11: mashed-together names as the mailbox, with a familiar (old) domain.
SCREENSHOT_SPAM_11 = [
    mk('"Everyday Cognitive Health" <LeeNBarthHectorMGreenhalgh@petrifiedmotion.com>',
       "\U0001F489 The breakthrough found addressing memory loss", "<img src='x'>"),
]

# Round 12: generic name sharing one word with the domain.
SCREENSHOT_SPAM_12 = [
    mk('"Home Insurance Quotes" <Hello@homerenovationmaintenance.info>', "Save Money on Home Insurance - Compare Quotes",
       "It's 2026, are you paying too much for your home insurance? Compare insurance rates. Enter ZIP Code."),
]

# Round 13: a person's name on a .org address that has nothing to do with it.
SCREENSHOT_SPAM_13 = [
    mk('"Fitzgerald Stowe" <info@mintdoorstep.org>', "Quick question", "<img src='x'>"),
]

LEGIT = [
    mk('"Mom" <mom.smith@aol.com>', "Dinner Sunday?", "Are you coming over Sunday?"),
    mk('"Chase Miller" <chase.miller@gmail.com>', "Game night", "Bring the controller."),
    mk('"Amazon.com" <shipment-tracking@amazon.com>', "Your package has shipped",
       "Your order is on the way.", auth="mx.aol.com; dmarc=pass; spf=pass"),
    mk('"Netflix" <info@mailer.netflix.com>', "New on Netflix", "Check out what's new."),
    mk('"T-Mobile" <noreply@t-mobile.com>', "Your bill is ready", "View your bill in the app."),
    mk('"Apple" <no_reply@email.apple.com>', "Your receipt from Apple", "Receipt"),
    mk('"Sac State Alumni" <alumni@csus.edu>', "Homecoming", "Join us this weekend."),
    mk('"Bob Jones" <bjones@sbcglobal.net>', "Fishing trip", "You in for Saturday?"),
    mk('"Comcast" <online.communications@alerts.comcast.net>', "Your bill is ready", "View your bill."),
    mk('"State Farm" <statefarm@email.statefarm.com>', "Your policy documents", "Your renewal is ready."),
    mk('"John Q Public" <jqpublic@yahoo.com>', "Lunch", "Tomorrow?"),
    mk('"Mike" <mike@smithfamily.net>', "Pics from the BBQ", "Here they are."),
    mk('"Bank of America Alerts" <onlinebanking@ealerts.bankofamerica.com>', "Your statement is ready", "View it online."),
    mk('"Chase Payment Alert" <no.reply.alerts@chase.com>', "Payment received", "We received your payment."),
    mk('"USPS Informed Delivery" <USPSInformeddelivery@email.informeddelivery.usps.com>', "Your mail today", "Mail coming."),
    mk('"Kaiser Permanente" <noreply@kp.org>', "Appointment reminder", "Your visit is tomorrow."),
    mk('"Jake Schmidt" <jschmidt@gmail.com>', "Saturday", "Still on?"),
    mk('"GitHub" <noreply@github.com>', "[caliAlex] Run failed", "Your workflow run failed."),
    mk('"Target" <Target@em.target.com>', "Weekend deals", "Shop deals."),
    mk('"Costco Wholesale" <costco@digital.costco.com>', "Member savings", "This week's savings."),
    mk('"Ticketmaster" <customer_support@email.ticketmaster.com>', "Your tickets", "Order confirmed."),
    mk('"Jos\u00e9 Pe\u00f1a" <jose.pena@gmail.com>', "Caf\u00e9 ma\u00f1ana?", "Nos vemos a las 10."),
    mk('"Zo\u00eb M\u00fcller" <zoe@web.de>', "\u00dcber das Treffen", "Bis bald."),
    mk('"Kaiser Care Team" <careteam@kp.org>', "Your visit summary", "See your after-visit summary."),
    mk('"Mom" <mama1960@aol.com>', "Call me", "When you get a sec."),
    mk('"AT&T" <att@info.att-mail.com>', "Your bill is ready", "View your bill."),
    mk('"Mary Ann Smith" <MaryAnnSmith@gmail.com>', "Lunch?", "Free Thursday?"),
    mk('"Customer Support" <support@ticketmaster.com>', "Your ticket question", "We replied to your request."),
    mk('"Sarah Lee" <slee@sacfoodbank.org>', "Volunteer shift", "See you Saturday."),
    mk('"Sacramento Food Bank" <news@sacramentofoodbank.org>', "December update", "Thank you for your support."),
    mk('"Home Depot" <HomeDepot@order.homedepot.com>', "Your order is ready", "Pick up today."),
    mk('"Credit Karma" <noreply@mail.creditkarma.com>', "Your score changed", "See what changed."),
    mk('"Jake" <JakeMiller@outlook.com>', "Game night", "Bring chips."),
    # Trademark symbols and ligatures are normal typography, not disguised letters.
    mk('"Best Buy" <BestBuyInfo@emailinfo.bestbuy.com>', "Your Apple AirPods\u2122 Pro order has shipped",
       "Your \ufb01nal receipt for Kindle\u00ae Paperwhite."),
]


from spam_filter.classifier import registered_domain as _rd
from email.utils import parseaddr as _pa
RULES["_familiar_domains"] = {_rd(_pa(m["From"])[1].split("@")[1]) for m in LEGIT}


class ScreenshotSpam(unittest.TestCase):
    def test_caught_without_blocklist(self):
        rules = dict(RULES, blocklist_domains=[], blocklist_domain_contains=[])
        for msg in SCREENSHOT_SPAM:
            v = classify(msg, rules)
            self.assertTrue(v.is_spam(T), f"missed {msg['From']}: {v.score} {v.reasons}")

    def test_round2_caught_without_blocklist(self):
        rules = dict(RULES, blocklist_domains=[], blocklist_domain_contains=[])
        for msg in SCREENSHOT_SPAM_2 + SCREENSHOT_SPAM_3 + SCREENSHOT_SPAM_4 + SCREENSHOT_SPAM_5 + SCREENSHOT_SPAM_6 + SCREENSHOT_SPAM_7 + SCREENSHOT_SPAM_8 + SCREENSHOT_SPAM_9 + SCREENSHOT_SPAM_10 + SCREENSHOT_SPAM_11 + SCREENSHOT_SPAM_12 + SCREENSHOT_SPAM_13:
            v = classify(msg, rules)
            self.assertTrue(v.is_spam(T), f"missed {msg['From']}: {v.score} {v.reasons}")

    def test_caught_with_blocklist(self):
        for msg in SCREENSHOT_SPAM:
            self.assertTrue(classify(msg, RULES).is_spam(T), msg["From"])


class Legit(unittest.TestCase):
    def test_not_flagged(self):
        for msg in LEGIT:
            v = classify(msg, RULES)
            self.assertFalse(v.is_spam(T), f"false positive {msg['From']}: {v.score} {v.reasons}")

    def test_old_spam_in_inbox_gets_no_familiar_credit(self):
        wv = mk('"The wvramuse" <chikolasa@goj.wvramuse.com>', "wvramuse", "Two Voices. Take a walk.")
        rules = dict(RULES, blocklist_domains=[], _familiar_domains={"wvramuse.com"})
        v = classify(wv, rules)
        self.assertTrue(v.is_spam(T), f"{v.score} {v.reasons}")

    def test_old_spam_domain_in_inbox_still_caught(self):
        msg = SCREENSHOT_SPAM_8[0]
        rules = dict(RULES, blocklist_domains=[], _familiar_domains={"newarkusia.com"})
        v = classify(msg, rules)
        self.assertTrue(v.is_spam(T), f"{v.score} {v.reasons}")

    def test_trademark_symbol_is_not_a_lookalike(self):
        from spam_filter.classifier import has_fancy_letters
        self.assertFalse(has_fancy_letters("Your Amazon.com order of Apple AirPods\u2122 Pro has shipped"))
        self.assertFalse(has_fancy_letters("\ufb01nal offer"))
        self.assertTrue(has_fancy_letters("M\u1d0f\u0274\u1d07\u028f"))
        self.assertTrue(has_fancy_letters("\U0001d405\U0001d411\U0001d404\U0001d404"))  # bold FREE

    def test_junk_folder_learning_skips_long_time_senders(self):
        # A real store you've heard from for weeks: one stray copy in Junk must not snowball.
        msg = mk('"Daily Deals" <deals@shop.example-store.com>', "Your weekly deals", "Deals inside.")
        rules = dict(RULES, _learned_junk_domains={"example-store.com"}, _familiar_domains={"example-store.com"})
        self.assertFalse(classify(msg, rules).is_spam(T))

    def test_mashed_names_caught_even_from_familiar_domain(self):
        rules = dict(RULES, blocklist_domains=[], _familiar_domains={"petrifiedmotion.com"})
        v = classify(SCREENSHOT_SPAM_11[0], rules)
        self.assertTrue(v.is_spam(T), f"{v.score} {v.reasons}")

    def test_generic_name_caught_even_from_familiar_domain(self):
        rules = dict(RULES, blocklist_domains=[], _familiar_domains={"homerenovationmaintenance.info"})
        v = classify(SCREENSHOT_SPAM_12[0], rules)
        self.assertTrue(v.is_spam(T), f"{v.score} {v.reasons}")

    def test_unrelated_dot_org_caught_even_when_familiar(self):
        rules = dict(RULES, blocklist_domains=[], _familiar_domains={"mintdoorstep.org"})
        v = classify(SCREENSHOT_SPAM_13[0], rules)
        self.assertTrue(v.is_spam(T), f"{v.score} {v.reasons}")

    def test_allowlist_wins(self):
        rules = dict(RULES, allowlist_domains=["lendingfuture-compass.org"])
        self.assertFalse(classify(SCREENSHOT_SPAM[4], rules).is_spam(T))

    def test_dmarc_fail_impersonation(self):
        msg = mk('"PayPal" <service@paypa1-secure.info>', "Account suspended",
                 "Unusual activity. Verify your account.", auth="dmarc=fail")
        self.assertTrue(classify(msg, RULES).is_spam(T))


if __name__ == "__main__":
    unittest.main()
