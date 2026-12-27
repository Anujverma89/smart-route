"""Every message the customer can receive.

The model only chooses tools and never writes to the customer, so it cannot promise a
refund or claim that something is booked when it is not. The NDR desk should check the
Hindi, Hinglish and Tamil wording before this goes live.
"""

from datetime import date

DEFAULT_LANGUAGE = "en"

WEEKDAYS = {
    "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split(),
    "hinglish": "Somvar Mangalvar Budhvar Guruvar Shukravar Shanivar Ravivar".split(),
    "hi": "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split(),
    "ta": "திங்கள் செவ்வாய் புதன் வியாழன் வெள்ளி சனி ஞாயிறு".split(),
}

SLOTS = {
    "en": {"morning": "morning", "afternoon": "afternoon", "evening": "evening"},
    "hinglish": {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"},
    "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
    "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"},
}

MESSAGES = {
    "opening": {
        "en": "Hi {name}, this is Dellivery about your {brand} order ({items}). {question} "
        "Reply STOP to stop these messages.",
        "hinglish": "Namaste {name}, Dellivery se aapke {brand} order ({items}) ke baare "
        "mein. {question} Messages band karne ke liye STOP likhein.",
        "hi": "नमस्ते {name}, आपके {brand} ऑर्डर ({items}) के बारे में Dellivery से संदेश। "
        "{question} ये संदेश बंद करने के लिए STOP लिखें।",
        "ta": "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ({items}) குறித்து Dellivery-இலிருந்து. "
        "{question} இந்த செய்திகளை நிறுத்த STOP என அனுப்பவும்.",
    },
    "reminder": {
        "en": "A reminder about your {brand} delivery. {question}",
        "hinglish": "Aapki {brand} delivery ke baare mein ek reminder. {question}",
        "hi": "आपकी {brand} डिलीवरी के बारे में एक रिमाइंडर। {question}",
        "ta": "உங்கள் {brand} டெலிவரி குறித்த நினைவூட்டல். {question}",
    },
    # What we ask for each NDR reason code.
    "CUSTOMER_NOT_REACHABLE": {
        "en": "We could not reach you for delivery. When should we try again?",
        "hinglish": "Delivery ke time aapse contact nahi ho paya. Hum dobara kab aayein?",
        "hi": "डिलीवरी के समय आपसे संपर्क नहीं हो सका। हम दोबारा कब आएँ?",
        "ta": "டெலிவரியின் போது உங்களை தொடர்பு கொள்ள முடியவில்லை. மீண்டும் எப்போது வரலாம்?",
    },
    "FUTURE_DELIVERY_REQUESTED": {
        "en": "You asked for delivery later. Which day and time suit you?",
        "hinglish": "Aapne baad mein delivery ke liye kaha tha. Kaunsa din aur time theek "
        "rahega?",
        "hi": "आपने बाद में डिलीवरी के लिए कहा था। कौन सा दिन और समय ठीक रहेगा?",
        "ta": "பிறகு டெலிவரி செய்யுமாறு கேட்டிருந்தீர்கள். எந்த நாள், நேரம் வசதியாக இருக்கும்?",
    },
    "ADDRESS_ISSUE": {
        "en": "We could not find your address. Please send the house number, a landmark "
        "and the pincode.",
        "hinglish": "Humein aapka address nahi mila. Ghar ka number, landmark aur pincode "
        "bhejein.",
        "hi": "हमें आपका पता नहीं मिला। कृपया मकान नंबर, लैंडमार्क और पिनकोड भेजें।",
        "ta": "உங்கள் முகவரியை கண்டுபிடிக்க முடியவில்லை. வீட்டு எண், அருகிலுள்ள அடையாளம், "
        "பின்கோடு அனுப்பவும்.",
    },
    "COD_NOT_READY": {
        "en": "Cash was not ready at delivery. Would you like to pay online, or choose "
        "another day?",
        "hinglish": "Delivery ke time cash ready nahi tha. Aap online pay karenge, ya koi "
        "aur din chahiye?",
        "hi": "डिलीवरी के समय नकद उपलब्ध नहीं था। क्या आप ऑनलाइन भुगतान करेंगे, या कोई और "
        "दिन चुनेंगे?",
        "ta": "டெலிவரியின் போது பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்துகிறீர்களா, அல்லது வேறு "
        "நாள் வேண்டுமா?",
    },
    "CUSTOMER_REFUSED": {
        "en": "The delivery was refused. Do you still want this order?",
        "hinglish": "Delivery lene se mana kiya gaya tha. Kya aapko yeh order ab bhi "
        "chahiye?",
        "hi": "डिलीवरी लेने से मना किया गया था। क्या आपको यह ऑर्डर अब भी चाहिए?",
        "ta": "டெலிவரி மறுக்கப்பட்டது. இந்த ஆர்டர் உங்களுக்கு இன்னும் வேண்டுமா?",
    },
    # Questions about missing or wrong details.
    "ask_day": {
        "en": "Which day should we deliver? We can come today or in the next 3 days, "
        "except Sunday.",
        "hinglish": "Kis din delivery karein? Aaj ya agle 3 din mein aa sakte hain, Sunday "
        "ko chhodkar.",
        "hi": "किस दिन डिलीवरी करें? हम आज या अगले 3 दिनों में आ सकते हैं, रविवार को छोड़कर।",
        "ta": "எந்த நாளில் டெலிவரி செய்யலாம்? இன்று அல்லது அடுத்த 3 நாட்களில் வரலாம், "
        "ஞாயிறு தவிர.",
    },
    "ask_slot": {
        "en": "What time suits you: morning, afternoon or evening?",
        "hinglish": "Kaunsa time theek rahega: subah, dopahar ya shaam?",
        "hi": "कौन सा समय ठीक रहेगा: सुबह, दोपहर या शाम?",
        "ta": "எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
    },
    "day_not_allowed": {
        "en": "We cannot deliver on that day. Please choose today or one of the next 3 "
        "days, except Sunday.",
        "hinglish": "Us din delivery nahi ho sakti. Aaj ya agle 3 din mein se koi din "
        "batayein, Sunday ko chhodkar.",
        "hi": "उस दिन डिलीवरी नहीं हो सकती। कृपया आज या अगले 3 दिनों में से कोई दिन चुनें, "
        "रविवार को छोड़कर।",
        "ta": "அந்த நாளில் டெலிவரி செய்ய முடியாது. இன்று அல்லது அடுத்த 3 நாட்களில் ஒன்றை "
        "தேர்வு செய்யவும், ஞாயிறு தவிர.",
    },
    "ask_house_number": {
        "en": "Please send your house or flat number and street.",
        "hinglish": "Apna ghar ya flat number aur gali bhejein.",
        "hi": "कृपया अपना मकान या फ्लैट नंबर और गली भेजें।",
        "ta": "உங்கள் வீட்டு எண் மற்றும் தெருவை அனுப்பவும்.",
    },
    "ask_landmark": {
        "en": "Please send a landmark near your address.",
        "hinglish": "Apne address ke paas ka koi landmark bhejein.",
        "hi": "कृपया अपने पते के पास का कोई लैंडमार्क भेजें।",
        "ta": "உங்கள் முகவரிக்கு அருகிலுள்ள அடையாளத்தை அனுப்பவும்.",
    },
    "ask_pincode": {
        "en": "Please send your 6-digit pincode.",
        "hinglish": "Apna 6 digit ka pincode bhejein.",
        "hi": "कृपया अपना 6 अंकों का पिनकोड भेजें।",
        "ta": "உங்கள் 6 இலக்க பின்கோடை அனுப்பவும்.",
    },
    "invalid_pincode": {
        "en": "Pincode {pincode} is not correct. Please send the 6-digit pincode.",
        "hinglish": "Pincode {pincode} sahi nahi hai. 6 digit ka pincode bhejein.",
        "hi": "पिनकोड {pincode} सही नहीं है। कृपया 6 अंकों का पिनकोड भेजें।",
        "ta": "பின்கோடு {pincode} சரியில்லை. 6 இலக்க பின்கோடை அனுப்பவும்.",
    },
    "pincode_not_served": {
        "en": "We do not deliver to pincode {pincode}. Please check the pincode.",
        "hinglish": "Pincode {pincode} par delivery nahi hoti. Pincode check karke bhejein.",
        "hi": "पिनकोड {pincode} पर डिलीवरी नहीं होती। कृपया पिनकोड जाँचकर भेजें।",
        "ta": "பின்கோடு {pincode}-க்கு டெலிவரி இல்லை. பின்கோடை சரிபார்த்து அனுப்பவும்.",
    },
    "ask_change": {
        "en": "Okay, nothing has been changed. What would you like to do?",
        "hinglish": "Theek hai, kuch change nahi kiya hai. Aap kya karna chahenge?",
        "hi": "ठीक है, कोई बदलाव नहीं किया गया है। आप क्या करना चाहेंगे?",
        "ta": "சரி, எந்த மாற்றமும் செய்யவில்லை. என்ன செய்ய விரும்புகிறீர்கள்?",
    },
    # Asked before any change is written to the TMS.
    "confirm_reattempt": {
        "en": "We will deliver on {weekday}, {day} in the {slot}. Is this correct?",
        "hinglish": "Delivery {weekday}, {day} ko {slot} mein hogi. Kya yeh sahi hai?",
        "hi": "डिलीवरी {weekday}, {day} को {slot} में होगी। क्या यह सही है?",
        "ta": "{weekday}, {day} அன்று {slot} டெலிவரி செய்யப்படும். இது சரியா?",
    },
    "confirm_address": {
        "en": "New address: {line1}, near {landmark}, {city} {pincode}. Is this correct?",
        "hinglish": "Naya address: {line1}, {landmark} ke paas, {city} {pincode}. Kya yeh "
        "sahi hai?",
        "hi": "नया पता: {line1}, {landmark} के पास, {city} {pincode}। क्या यह सही है?",
        "ta": "புதிய முகவரி: {line1}, {landmark} அருகில், {city} {pincode}. இது சரியா?",
    },
    "confirm_prepaid": {
        "en": "You will pay INR {amount} online instead of cash. We will send a payment "
        "link. Is this correct?",
        "hinglish": "Aap cash ki jagah INR {amount} online pay karenge. Hum payment link "
        "bhejenge. Kya yeh sahi hai?",
        "hi": "आप नकद की जगह INR {amount} ऑनलाइन भुगतान करेंगे। हम पेमेंट लिंक भेजेंगे। क्या "
        "यह सही है?",
        "ta": "பணத்திற்கு பதிலாக INR {amount} ஆன்லைனில் செலுத்துவீர்கள். கட்டண இணைப்பை "
        "அனுப்புவோம். இது சரியா?",
    },
    "confirm_return": {
        "en": "We will cancel this delivery and return the order to the seller. Is this "
        "correct?",
        "hinglish": "Hum delivery cancel karke order seller ko wapas bhej denge. Kya yeh "
        "sahi hai?",
        "hi": "हम डिलीवरी रद्द करके ऑर्डर विक्रेता को वापस भेज देंगे। क्या यह सही है?",
        "ta": "டெலிவரியை ரத்து செய்து ஆர்டரை விற்பனையாளருக்கு திருப்பி அனுப்புவோம். இது "
        "சரியா?",
    },
    # Sent only after the TMS has accepted the change.
    "done_reattempt": {
        "en": "Done. Your delivery is booked for {weekday}, {day} in the {slot}.",
        "hinglish": "Ho gaya. Aapki delivery {weekday}, {day} ko {slot} mein book hai.",
        "hi": "हो गया। आपकी डिलीवरी {weekday}, {day} को {slot} में बुक है।",
        "ta": "முடிந்தது. உங்கள் டெலிவரி {weekday}, {day} அன்று {slot} பதிவு செய்யப்பட்டது.",
    },
    "done_address": {
        "en": "Done. Your address is updated. Which day and time should we deliver?",
        "hinglish": "Ho gaya. Aapka address update ho gaya hai. Kis din aur kis time "
        "delivery karein?",
        "hi": "हो गया। आपका पता बदल दिया गया है। किस दिन और किस समय डिलीवरी करें?",
        "ta": "முடிந்தது. உங்கள் முகவரி மாற்றப்பட்டது. எந்த நாள், நேரம் டெலிவரி செய்யலாம்?",
    },
    "done_prepaid": {
        "en": "Done. You will get a payment link. Which day and time should we deliver?",
        "hinglish": "Ho gaya. Aapko payment link mil jayega. Kis din aur kis time delivery "
        "karein?",
        "hi": "हो गया। आपको पेमेंट लिंक मिल जाएगा। किस दिन और किस समय डिलीवरी करें?",
        "ta": "முடிந்தது. கட்டண இணைப்பு உங்களுக்கு வரும். எந்த நாள், நேரம் டெலிவரி "
        "செய்யலாம்?",
    },
    "done_return": {
        "en": "Done. The delivery is cancelled and the order will go back to the seller.",
        "hinglish": "Ho gaya. Delivery cancel ho gayi hai aur order seller ko wapas jayega.",
        "hi": "हो गया। डिलीवरी रद्द कर दी गई है और ऑर्डर विक्रेता को वापस जाएगा।",
        "ta": "முடிந்தது. டெலிவரி ரத்து செய்யப்பட்டது, ஆர்டர் விற்பனையாளருக்கு திரும்பும்.",
    },
    "already_resolved": {
        "en": "A change is already recorded for this delivery, so we did not change it "
        "again. Our team will contact you if you need something else.",
        "hinglish": "Is delivery ke liye pehle se ek change darj hai, isliye dobara change "
        "nahi kiya. Hamari team aapse contact karegi.",
        "hi": "इस डिलीवरी के लिए पहले से एक बदलाव दर्ज है, इसलिए दोबारा बदलाव नहीं किया गया। "
        "हमारी टीम आपसे संपर्क करेगी।",
        "ta": "இந்த டெலிவரிக்கு ஏற்கனவே ஒரு மாற்றம் பதிவாகியுள்ளது, எனவே மீண்டும் மாற்றவில்லை. "
        "எங்கள் குழு உங்களை தொடர்பு கொள்ளும்.",
    },
    "link_already_sent": {
        "en": "Your payment link has already been sent. Which day and time should we "
        "deliver?",
        "hinglish": "Payment link pehle hi bheja ja chuka hai. Kis din aur kis time "
        "delivery karein?",
        "hi": "पेमेंट लिंक पहले ही भेजा जा चुका है। किस दिन और किस समय डिलीवरी करें?",
        "ta": "கட்டண இணைப்பு ஏற்கனவே அனுப்பப்பட்டது. எந்த நாள், நேரம் டெலிவரி செய்யலாம்?",
    },
    "delivered": {
        "en": "Your {brand} order has been delivered.",
        "hinglish": "Aapka {brand} order deliver ho chuka hai.",
        "hi": "आपका {brand} ऑर्डर डिलीवर हो चुका है।",
        "ta": "உங்கள் {brand} ஆர்டர் டெலிவரி செய்யப்பட்டது.",
    },
    # Read out on the follow-up call, which records the answer after a beep.
    "call": {
        "en": "Hello, this is Dellivery about your {brand} order. {question} "
        "Please answer after the beep. Your answer will be recorded.",
        "hinglish": "नमस्ते, आपके {brand} ऑर्डर के बारे में Dellivery से कॉल है। {question} "
        "कृपया बीप के बाद जवाब दें। आपका जवाब रिकॉर्ड किया जाएगा।",
        "hi": "नमस्ते, आपके {brand} ऑर्डर के बारे में Dellivery से कॉल है। {question} "
        "कृपया बीप के बाद जवाब दें। आपका जवाब रिकॉर्ड किया जाएगा।",
        "ta": "வணக்கம், உங்கள் {brand} ஆர்டர் குறித்து Dellivery-இலிருந்து அழைக்கிறோம். "
        "{question} பீப் ஒலிக்குப் பிறகு பதிலளிக்கவும். உங்கள் பதில் பதிவு செய்யப்படும்.",
    },
    "no_offers": {
        "en": "We cannot offer discounts or refunds. Would you like a new delivery day, or "
        "should we return the order?",
        "hinglish": "Hum discount ya refund nahi de sakte. Aapko naya delivery din chahiye, "
        "ya order wapas bhej dein?",
        "hi": "हम छूट या रिफंड नहीं दे सकते। क्या आपको डिलीवरी के लिए नया दिन चाहिए, या ऑर्डर "
        "वापस भेज दें?",
        "ta": "தள்ளுபடி அல்லது பணம் திரும்ப வழங்க இயலாது. புதிய டெலிவரி நாள் வேண்டுமா, "
        "அல்லது ஆர்டரை திருப்பி அனுப்பலாமா?",
    },
    "redirect": {
        "en": "I can only help with this delivery. {question}",
        "hinglish": "Main sirf is delivery mein madad kar sakta hoon. {question}",
        "hi": "यहाँ केवल इस डिलीवरी से जुड़ी मदद मिल सकती है। {question}",
        "ta": "இந்த டெலிவரி குறித்து மட்டுமே உதவ முடியும். {question}",
    },
    "handoff": {
        "en": "Sorry for the trouble. Our team will help you with this delivery.",
        "hinglish": "Pareshani ke liye maaf kijiye. Is delivery mein hamari team aapki madad "
        "karegi.",
        "hi": "परेशानी के लिए क्षमा करें। इस डिलीवरी में हमारी टीम आपकी मदद करेगी।",
        "ta": "சிரமத்திற்கு மன்னிக்கவும். இந்த டெலிவரியில் எங்கள் குழு உங்களுக்கு உதவும்.",
    },
    "opted_out": {
        "en": "Done. We will not message you again.",
        "hinglish": "Theek hai. Hum aapko dobara message nahi karenge.",
        "hi": "ठीक है। हम आपको दोबारा संदेश नहीं भेजेंगे।",
        "ta": "சரி. இனி உங்களுக்கு செய்தி அனுப்ப மாட்டோம்.",
    },
}


def render(key: str, language: str | None, **values: object) -> str:
    texts = MESSAGES[key]
    return texts.get(language or DEFAULT_LANGUAGE, texts[DEFAULT_LANGUAGE]).format(
        **values
    )


def delivery_values(
    language: str | None, delivery_date: date, slot: str
) -> dict[str, str]:
    language = language if language in WEEKDAYS else DEFAULT_LANGUAGE
    return {
        "weekday": WEEKDAYS[language][delivery_date.weekday()],
        "day": f"{delivery_date:%d/%m}",
        "slot": SLOTS[language][slot],
    }
