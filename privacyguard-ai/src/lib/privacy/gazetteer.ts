import { normalizeArabicWord } from './normalize';

const set = (words: string): Set<string> =>
  new Set(words.split(/\s+/).filter(Boolean).map(normalizeArabicWord));

/** أسماء أولى عربية شائعة (قائمة محلية، تُستخدم كبذرة لاكتشاف الأسماء). */
export const AR_FIRST_NAMES = set(`
محمد أحمد محمود مصطفى عبدالله عبدالرحمن عبدالعزيز عبدالمجيد عبدالملك عبدالكريم عبدالرحيم عبداللطيف
عبدالإله عبدالمحسن عبدالوهاب عبدالهادي عبدالسلام عبدالحميد عبدالقادر عبدالرزاق عبدالعظيم عبدالغني
خالد فهد سعود سلمان فيصل تركي بندر نايف نواف مشعل متعب مقرن سطام طلال وليد ماجد ناصر منصور
سعد سعيد سالم سليمان صالح صلاح عمر عثمان علي حسن حسين حمد حمود حمزة إبراهيم إسماعيل إسحاق يوسف
يعقوب يحيى زكريا عيسى موسى هارون داود أيوب يونس إدريس نوح آدم طارق زياد زيد مازن معاذ أنس أسامة
ياسر عمار بلال مهند مؤيد معتز هشام هيثم وائل رائد رامي سامي هاني عادل عماد جمال كمال جلال نبيل
شريف كريم أمين مؤمن بدر راشد رشيد ثامر عامر مروان عدنان غسان باسم بسام فراس قصي لؤي عدي
ريان راكان مشاري أنور أشرف أيمن أكرم حاتم حازم جابر جاسم قاسم كاظم مهدي هادي رضا مرتضى
علاء بهاء ضياء فارس فواز فايز فؤاد غازي ماهر مالك مبارك مسفر مطلق مساعد معيض عايض عوض عطية
ثنيان دخيل ضيف مقبل مرزوق هذال شافي ظافر سيف سلطان سامر تامر نادر نزار زكي لطفي شادي فادي جهاد
فاطمة عائشة خديجة مريم زينب رقية أسماء سارة هاجر آمنة نورة نوره نوف منيرة موضي الجوهرة العنود
هيفاء هيلة حصة لطيفة مها منال منى هدى هند هيا وفاء وعد ريم ريما رنا رهف روان رزان رغد ربى
لمى لينا لين ليلى لجين لمياء دانة دانا دينا ديمة دلال جواهر جميلة حنان حنين حياة خلود سلمى
سمر سحر سهى سهام سناء سعاد شهد شيماء شروق عبير عفاف غادة غدير فرح فجر أمل آمال أحلام إيمان
إسراء آلاء أروى أريج بشرى بسمة بدور تهاني ثريا نجلاء نجود نهى نهلة ندى نادية ناديا ياسمين يسرى
جود جنى تالا لانا ملاك مشاعل مضاوي وجدان وسن ابتسام انتصار رحمة نور نورا هالة هبة صفية سمية
`);

/** أسماء قد تكون كلمات عادية؛ لا تُعتمد منفردة إلا بوجود لقب أو اسم مرافق. */
export const AR_AMBIGUOUS_NAMES = set(`
سعيد جميل كريم صالح أمل نور حسن علي عادل ماجد رائد سالم وفاء إيمان رحمة هدى منى فرح بدر فجر ريم
غدير حنان أمين مؤمن رشيد شريف نبيل سامي هاني راشد سلطان جمال كمال جلال بهاء ضياء سناء آمال أحلام
بشرى ندى شهد جود وعد سعد عمر حمد نصر مالك مبارك فارس ماهر نادر زكي هادي مهدي رضا عامر جابر
قاسم صلاح علاء سيف ضيف عوض عطية مطلق مساعد مقبل مرزوق شافي ظافر جهاد سحر سمر عبير شروق حياة
خلود حنين دلال جواهر جميلة لطيفة منال انتصار ابتسام بسمة ملاك مشاعل وجدان وسن ياسمين هبة هالة
لين نورة نوره هيا مها ربى جنى سهام عفاف ثريا منيرة حصة أسماء باسم العنود الجوهرة آدم زيد
`);

/** أدوات الربط داخل الاسم المركّب. */
export const AR_NAME_CONNECTORS = set(`بن ابن بنت آل أبو أبا أبي بو عبد`);

/** أسماء عائلات شائعة لا تنتهي بياء النسبة. */
export const AR_FAMILY_NAMES = set(`
الفيصل العمر السديس العثيمين الجبير الرشيد الراشد السالم الصالح الناصر المنصور الحمد السعد الفهد
الخالد السليمان العبدالله العبدالعزيز الإبراهيم المحمد العلي الحسن الحسين اليوسف العيسى الموسى
الزامل السويلم الخريف الفوزان الجاسر الماجد المطلق الحميد الفرج النمر الصقر الدخيل الشايع
المهنا الخليفة الثنيان السعدون باوزير باعشن بخاري باحارث بامحرز الصباح
`);

/** صفات تبدأ بـ «ال» وتنتهي بياء لكنها ليست أسماء عائلات. */
export const AR_NISBA_STOP = set(`
الحالي الماضي التالي الثاني الرئيسي المالي الإداري الوطني السعودي العربي الحكومي الرسمي الأكاديمي
العلمي السنوي الشهري اليومي الأساسي النهائي الداخلي الخارجي القانوني الفني التقني الطبي التي الذي
الأولي الدولي المحلي الإقليمي التنفيذي الاستشاري التجاري الصناعي الزراعي التعليمي الصحي الأمني
العسكري المدني الشخصي الوظيفي المهني البنكي المصرفي الجامعي المدرسي الأسبوعي الفصلي الكلي الجزئي
الفعلي العملي النظري الإلكتروني الرقمي الذكي الاصطناعي الآلي اليدوي الفوري الدوري الاستثنائي
العادي الإضافي الأصلي الفرعي الجانبي المركزي الميداني الإعلامي الثقافي الاجتماعي الاقتصادي
السياسي الديني الإسلامي الخيري التطوعي الرياضي الباقي الكافي الوافي العالي الغالي
الجاري الساري الحقيقي الطبيعي المثالي الإجمالي الصافي الضروري الإلزامي الاختياري
`);

/** ألقاب قوية: الكلمة التالية اسم في الغالب. */
export const AR_STRONG_TITLES = set(`
الدكتور الدكتورة السيد السيدة الأستاذ الأستاذة المهندس المهندسة الشيخ الشيخة الأمير الأميرة
المحامي المحامية القاضي الآنسة الأخ الأخت الحاج الحاجة البروفيسور
`);

/** اختصارات الألقاب (متبوعة بنقطة أو شرطة مائلة): د. أ. م. */
export const AR_TITLE_ABBREVIATIONS = set(`د أ م`);

/** أدوار/صفات: الاسم الذي يليها يُعتمد ولو كان منفرداً وملتبساً. */
export const AR_ROLE_TRIGGERS = set(`
الموظف الموظفة المدير المديرة الطالب الطالبة المريض المريضة المدعو المدعوة الزميل الزميلة
معالي سعادة سمو فضيلة المواطن المواطنة المقيم المقيمة العميل العميلة المراجع المراجعة المشرف
المشرفة الباحث الباحثة المستشار المستشارة الرئيس الرئيسة النائب العضو المتهم المدعي الشاهد
الشاهدة الوكيل المحاسب المحاسبة السكرتير السكرتيرة المعلم المعلمة الطبيب الطبيبة الممرض الممرضة
العامل العاملة المتدرب المتدربة المرشح المرشحة المتقدم المتقدمة المذكور المذكورة اسمه اسمها
واسمه واسمها يدعى تدعى والده والدته زوجته زوجها ابنه ابنته أخوه أخته
قال قالت ذكر ذكرت أفاد أفادت أكد أكدت أوضح أوضحت صرح صرحت أضاف أضافت وقال وقالت وذكر وأفاد وأكد وأوضح وأضاف
حضر حضرت وحضر غاب اعتذر واعتذر وافق ووافق اقترح واقترح طلب وطلب
`);

/** كلمات وظيفية لا تكون اسماً بعد لقب قوي. */
export const AR_ROLE_WORDS = set(`
مدير مديرة رئيس رئيسة وكيل عميد مشرف مشرفة نائب مساعد مستشار سكرتير محاسب عضو منسق مسؤول
المدير المديرة الرئيس الرئيسة الوكيل العميد المشرف النائب المساعد المستشار المسؤول المنسق العام
العامة المحترم المحترمة الفاضل الفاضلة الكريم الكريمة المعالج المختص المشارك المناوب
`);

/** كلمات توقف عربية: تنهي أي تسلسل اسم أو عنوان. */
export const AR_STOPWORDS = set(`
في من إلى الى على عن مع و أو او ثم حيث الذي التي الذين اللذين هو هي هم هن كان كانت كانوا قال قالت
أن إن ان أنه إنه بأن لأن قد لقد هذا هذه ذلك تلك هؤلاء بعد قبل عند عبر حول خلال بين ضد منذ حتى
لكن بل لا لم لن ما هل كل بعض غير رقم بتاريخ يوم صاحب صاحبة كما أي بشأن بخصوص حسب ضمن لدى
نحو فقط أيضا أيضاً تم يتم سوف ليس إذا اذا لو عندما بينما حين أثناء وفق وفقاً طبقاً نظراً بسبب
بموجب بواسطة تحت فوق أمام خلف داخل خارج جانب قرب بجوار مقابل تجاه حفظه الله
رحمه وفقه سلمه هاتف جوال بريد هوية فاكس تحويلة مدينة محافظة منطقة بمدينة بمحافظة بمنطقة
`);

const lower = (words: string): Set<string> => new Set(words.split(/\s+/).filter(Boolean));

/** أسماء أولى إنجليزية وعربية بحروف لاتينية. */
export const EN_FIRST_NAMES = lower(`
James John Robert Michael William David Richard Joseph Thomas Charles Christopher Daniel Matthew
Anthony Donald Steven Paul Andrew Joshua Kenneth Kevin Brian George Edward Ronald Timothy Jason
Jeffrey Ryan Jacob Gary Nicholas Eric Jonathan Stephen Larry Justin Scott Brandon Benjamin Samuel
Gregory Frank Alexander Raymond Patrick Jack Dennis Jerry Tyler Aaron Henry Adam Douglas Nathan
Peter Zachary Kyle Walter Harold Jeremy Ethan Carl Keith Roger Gerald Christian Terry Sean Arthur
Austin Noah Lawrence Jesse Joe Bryan Billy Jordan Albert Dylan Bruce Willie Gabriel Alan Juan Logan
Wayne Ralph Roy Eugene Randy Vincent Russell Louis Philip Bobby Johnny Bradley Oliver Liam Lucas
Mary Patricia Jennifer Linda Elizabeth Barbara Susan Jessica Sarah Karen Nancy Lisa Margaret Betty
Sandra Ashley Dorothy Kimberly Emily Donna Michelle Carol Amanda Melissa Deborah Stephanie Rebecca
Laura Sharon Cynthia Kathleen Amy Shirley Angela Helen Anna Brenda Pamela Nicole Samantha Katherine
Emma Ruth Christine Catherine Debra Rachel Carolyn Janet Virginia Maria Heather Diane Julie Joyce
Victoria Kelly Christina Lauren Joan Evelyn Olivia Judith Megan Cheryl Martha Andrea Frances Hannah
Jacqueline Ann Gloria Jean Kathryn Alice Teresa Sara Janice Doris Madison Julia Sophia Isabella
Charlotte Amelia Mia Chloe Natalie Zoe Lucy Ella
Mohammed Mohammad Muhammad Mohamed Mohamad Ahmed Ahmad Mahmoud Mahmood Mustafa Abdullah Abdulrahman
Abdulaziz Abdulmajeed Abdulmalik Abdulkarim Khalid Khaled Fahad Fahd Saud Salman Faisal Turki Bandar
Nayef Nawaf Mishal Talal Waleed Walid Majed Majid Nasser Nasir Mansour Saad Saeed Said Salem Sulaiman
Suleiman Saleh Salah Omar Umar Othman Osman Ali Hassan Hasan Hussein Hussain Hamad Hamza Ibrahim
Ismail Yousef Yusuf Youssef Yousif Yaqoub Yahya Zakaria Issa Musa Mousa Haroun Dawood Ayoub Younis
Idris Tariq Tarek Ziad Zayed Zaid Mazen Moath Anas Osama Usama Yasser Yasir Ammar Bilal Mohannad
Hisham Haitham Wael Raed Rami Sami Hani Adel Emad Jamal Kamal Nabil Sharif Karim Kareem Amin Bader
Badr Rashid Rashed Thamer Amer Marwan Adnan Ghassan Bassam Firas Rayan Rakan Meshari Anwar Ashraf
Ayman Akram Hatem Hazem Jaber Jassim Qasim Mahdi Hadi Alaa Fares Fawaz Fayez Fouad Ghazi Maher Malik
Mubarak Sultan Samer Tamer Nader Nizar Jihad Fadi Shadi
Fatima Fatimah Aisha Aysha Khadija Maryam Mariam Zainab Zaynab Ruqayyah Asma Hajar Amina Noura Nora
Norah Nouf Munira Haifa Latifa Maha Manal Mona Huda Hind Haya Wafa Reem Rima Rana Rahaf Rawan Razan
Raghad Lama Lina Layla Leila Lujain Lamia Dana Dina Dima Dalal Jawaher Jamila Hanan Haneen Hayat
Kholoud Salma Samar Sahar Suha Siham Sana Suad Shahad Shaima Abeer Afaf Ghada Farah Amal Ahlam Iman
Eman Israa Arwa Areej Bushra Basma Tahani Najla Nuha Nahla Nada Nadia Yasmin Yasmeen Yusra
Mashael Wijdan Ibtisam Rahma Nour Noor Hala Hiba Safiya Sumaya Joud Tala Lana Malak
`);

/** أسماء إنجليزية ملتبسة (كلمات عادية) لا تُعتمد منفردة. */
export const EN_AMBIGUOUS_NAMES = lower(`
Will Mark Grace May June April Rose Joy Hope Faith Bill Rich Frank Jack Jean Joe Roy Carl Ann Art
Christian Jordan Austin Logan Madison Virginia Victoria Charlotte Said Ali Dana Sana Nada Mona Iman
Noor Nour Hala Malak Amin Sharif Sultan Malik Hadi Sami Jihad Adam Paul Peter Sara Ella Mia Lucy
`);

/** كلمات إنجليزية كبيرة الحرف الأول تنهي تسلسل الاسم. */
export const EN_STOPWORDS = lower(`
The A An And Or But If In On At To For From With By Of Is Are Was Were Be Has Have Had Will Would
He She They We You It His Her Their Our Your Its This That These Those Company Corporation Corp Inc
Ltd LLC University Bank Ministry Group Authority Hospital Department Project Committee Board Team
Street Road Avenue District City Monday Tuesday Wednesday Thursday Friday Saturday Sunday January
February March July August September October November December Manager Director Engineer Doctor
President Officer Chairman Secretary Professor Email Phone Mobile Tel Fax Address Date Report ID No
Please Dear Regards Sincerely Thanks Thank Subject Re Fw Mr Mrs Ms Miss Dr Prof Eng Sir Madam Sheikh
Saudi Arabia Riyadh Jeddah Dammam Mecca Makkah Medina Madinah Kingdom National Iqama IBAN Account
`);

export const EN_NAME_PARTICLES = lower(`bin bint ibn al el Al El Bin Abu abu van de von Van De`);
