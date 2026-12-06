"""Interface language (English / Français / العربية). The English text IS the key: t("Inbox") returns it unchanged in English, so
logic and tests never depend on the language. Covers navigation, page and section headings, statuses, tabs, primary buttons and
empty states; long explanatory sentences stay in English. Translations were written by an AI assistant: have a native speaker review.
"""
import streamlit as st

LANGS = {"English": "en", "Français": "fr", "العربية": "ar"}

TR: dict[str, tuple[str, str]] = {  # English: (French, Arabic)
    # navigation + pages
    "Dashboard": ("Tableau de bord", "لوحة القيادة"), "Inbox": ("Boîte de réception", "صندوق الوارد"), "Client files": ("Dossiers clients", "ملفات العملاء"),
    "Request details": ("Détail de la demande", "تفاصيل الطلب"), "Audit log": ("Journal d'audit", "سجل التدقيق"), "Reports": ("Rapports", "التقارير"),
    "Assistant": ("Assistant", "المساعد"), "Overview": ("Aperçu", "نظرة عامة"), "Requests": ("Demandes", "الطلبات"), "Review": ("Revue", "المراجعة"),
    "Request": ("Demande", "طلب"), "Traceability": ("Traçabilité", "التتبع"), "Analysis": ("Analyse", "التحليل"), "Files": ("Dossiers", "الملفات"),
    "Good morning": ("Bonjour", "صباح الخير"), "Good afternoon": ("Bon après-midi", "مساء الخير"), "Good evening": ("Bonsoir", "مساء الخير"),
    "Incoming client emails, uploads and everything waiting for ACORA or for you.": ("E-mails et documents clients reçus, et tout ce qui attend ACORA ou vous.", "رسائل ومستندات العملاء الواردة وكل ما ينتظر ACORA أو أنت."),
    "Every action ACORA and its users take, with time and outcome. Document contents are never logged.": ("Chaque action d'ACORA et de ses utilisateurs, avec l'heure et le résultat. Le contenu des documents n'est jamais enregistré.", "كل إجراء يقوم به ACORA ومستخدموه مع الوقت والنتيجة. لا يتم تسجيل محتوى المستندات أبداً."),
    "Select a request from the Inbox to review it.": ("Choisissez une demande dans la boîte de réception pour la revoir.", "اختر طلباً من صندوق الوارد لمراجعته."),
    # sections
    "Your queue": ("Votre file", "قائمتك"), "highest priority first": ("priorité la plus haute d'abord", "الأولوية الأعلى أولاً"), "Agent time": ("Temps de l'agent", "وقت الوكيل"),
    "Latest requests": ("Dernières demandes", "آخر الطلبات"), "Getting started": ("Pour commencer", "البدء"), "Mailbox": ("Boîte mail", "البريد"),
    "ACORA AI understanding": ("Compréhension par l'IA ACORA", "فهم ACORA بالذكاء الاصطناعي"), "Possible duplicates": ("Doublons possibles", "تكرارات محتملة"),
    "Corrections made": ("Corrections effectuées", "التصحيحات المنجزة"), "Proposed accounting entry": ("Écriture comptable proposée", "القيد المحاسبي المقترح"),
    "draft: nothing is posted": ("brouillon : rien n'est comptabilisé", "مسودة: لا يتم ترحيل أي شيء"), "Release to client": ("Envoi au client", "الإرسال إلى العميل"),
    "Decision history": ("Historique des décisions", "سجل القرارات"), "Internal comments": ("Commentaires internes", "ملاحظات داخلية"),
    "visible to your firm only": ("visibles uniquement par votre cabinet", "مرئية لمكتبكم فقط"), "ACORA suggests": ("ACORA suggère", "اقتراح ACORA"),
    # stat cards
    "Total requests": ("Demandes totales", "إجمالي الطلبات"), "Pending": ("En attente", "قيد الانتظار"), "Processed": ("Traitées", "تمت معالجتها"),
    "Needs attention": ("À traiter", "تحتاج انتباهاً"), "Approved": ("Approuvées", "تمت الموافقة"), "all time": ("depuis le début", "منذ البداية"),
    "awaiting a decision": ("en attente de décision", "بانتظار القرار"), "analysed by ACORA": ("analysées par ACORA", "حللها ACORA"),
    "corrections, rejections": ("corrections, rejets", "تصحيحات، رفض"), "released by you": ("validées par vous", "وافقت عليها"),
    # statuses, priorities, verification
    "Received": ("Reçue", "مستلمة"), "Processing": ("En traitement", "قيد المعالجة"), "Pending review": ("À valider", "بانتظار المراجعة"),
    "Rejected": ("Rejetée", "مرفوضة"), "Requires correction": ("À corriger", "تتطلب تصحيحاً"), "High": ("Haute", "عالية"), "Medium": ("Moyenne", "متوسطة"), "Low": ("Basse", "منخفضة"),
    "Verified": ("Vérifié", "تم التحقق"), "Warning": ("Avertissement", "تحذير"), "Error": ("Erreur", "خطأ"), "Needs human review": ("Revue humaine requise", "تتطلب مراجعة بشرية"),
    "Understood": ("Comprise", "مفهومة"), "Read": ("Lue", "مقروءة"), "Extracted": ("Extraite", "مستخرجة"), "Decision": ("Décision", "القرار"),
    # tabs
    "Incoming requests": ("Demandes reçues", "الطلبات الواردة"), "Import emails": ("Importer des e-mails", "استيراد الرسائل"), "New request / upload": ("Nouvelle demande / import", "طلب جديد / رفع"),
    "Verification results": ("Résultats de vérification", "نتائج التحقق"), "Extracted data": ("Données extraites", "البيانات المستخرجة"), "Extracted text": ("Texte extrait", "النص المستخرج"),
    "Document preview": ("Aperçu du document", "معاينة المستند"), "Client reply": ("Réponse au client", "الرد على العميل"), "Accountant approval": ("Validation du comptable", "موافقة المحاسب"),
    "Add documents": ("Ajouter des documents", "إضافة مستندات"), "Audit trail": ("Piste d'audit", "مسار التدقيق"),
    # buttons
    "Load demo inbox": ("Charger la boîte démo", "تحميل البريد التجريبي"), "Process new requests (full ACORA run)": ("Traiter les nouvelles demandes (ACORA complet)", "معالجة الطلبات الجديدة (تشغيل ACORA كامل)"),
    "Open": ("Ouvrir", "فتح"), "Run full ACORA processing": ("Lancer le traitement ACORA complet", "تشغيل معالجة ACORA الكاملة"), "Analyze with ACORA AI": ("Analyser avec l'IA ACORA", "تحليل بالذكاء الاصطناعي"),
    "Approve": ("Approuver", "موافقة"), "Send back for correction": ("Renvoyer pour correction", "إعادة للتصحيح"), "Reject": ("Rejeter", "رفض"), "Add comment": ("Ajouter un commentaire", "إضافة ملاحظة"),
    "Save changes": ("Enregistrer", "حفظ التغييرات"), "Approve & send": ("Approuver et envoyer", "موافقة وإرسال"), "Log out": ("Déconnexion", "تسجيل الخروج"),
    "Change password": ("Changer le mot de passe", "تغيير كلمة المرور"), "Test Claude connection": ("Tester la connexion à Claude", "اختبار الاتصال بـ Claude"), "Sign in": ("Se connecter", "تسجيل الدخول"),
    "Regenerate": ("Régénérer", "إعادة الإنشاء"), "Reopen for review": ("Rouvrir pour revue", "إعادة الفتح للمراجعة"), "Save correction": ("Enregistrer la correction", "حفظ التصحيح"),
    "Submit request": ("Envoyer la demande", "إرسال الطلب"), "Prepare CSV export": ("Préparer l'export CSV", "تجهيز تصدير CSV"), "Create client": ("Créer le client", "إنشاء العميل"),
    "Download verification report (PDF)": ("Télécharger le rapport de vérification (PDF)", "تنزيل تقرير التحقق (PDF)"), "Legend": ("Légende", "دليل الألوان"),
    # empty states
    "Your desk is empty": ("Votre bureau est vide", "مكتبك فارغ"), "The inbox is empty": ("La boîte de réception est vide", "صندوق الوارد فارغ"),
    "No request selected": ("Aucune demande sélectionnée", "لم يتم اختيار طلب"), "No verification yet": ("Pas encore de vérification", "لا يوجد تحقق بعد"),
    "No draft yet": ("Pas encore de brouillon", "لا توجد مسودة بعد"), "No audit events yet": ("Aucun événement d'audit", "لا توجد أحداث تدقيق بعد"),
    # new pages
    "Close": ("Fermer", "إغلاق"), "Settings": ("Paramètres", "الإعدادات"), "Account and display": ("Compte et affichage", "الحساب والعرض"), "AI engine": ("Moteur IA", "محرك الذكاء الاصطناعي"),
    "Security": ("Sécurité", "الأمان"), "Integrations": ("Intégrations", "التكاملات"), "Interface language": ("Langue de l'interface", "لغة الواجهة"),
    "Change password": ("Changer le mot de passe", "تغيير كلمة المرور"), "Language": ("Langue", "اللغة"), "Ask a question about your files": ("Posez une question sur vos dossiers", "اطرح سؤالاً عن ملفاتك"),
    "Business plan helper": ("Assistant plan d'affaires", "مساعد خطة العمل"), "Financial report": ("Rapport financier", "التقرير المالي"),
}


from frontend.i18n_more import MORE  # noqa: E402
TR.update({k: v for k, v in MORE.items() if k not in TR})


def lang() -> str:
    return st.session_state.get("lang", "en")


def t(text: str) -> str:
    if text is None or lang() == "en":
        return text
    pair = TR.get(text)
    return pair[0 if lang() == "fr" else 1] if pair else text


def direction_css() -> str:
    """Arabic reads right to left: the whole page, the sidebar included, is mirrored (sidebar on the right)."""
    if lang() != "ar":
        return ""
    return """<style>
[data-testid="stAppViewContainer"] { flex-direction: row-reverse; }
[data-testid="stMain"], [data-testid="stSidebar"], [data-testid="stSidebarContent"] { direction: rtl; }
[data-testid="stSidebar"] { border-right: 0 !important; border-left: 1px solid var(--rule); }
[data-testid="stMain"] .ph, [data-testid="stMain"] .sec, [data-testid="stMain"] p, [data-testid="stMain"] label { text-align: right; }
[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"]::after { left: auto; right: -10px; }
[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover { transform: translateX(-3px); }
.mono, .lt td.num, .lt th.num, [data-testid="stMain"] input { direction: ltr; unicode-bidi: plaintext; }
.lt th, .lt td { text-align: right; } .lt td.num, .lt th.num { text-align: left; }
</style>"""


_WRAPPED = False
_TEXT_FUNCS = ("button", "text_input", "text_area", "selectbox", "checkbox", "toggle", "date_input", "number_input", "caption", "info", "warning", "error",
               "success", "expander", "form_submit_button", "download_button", "chat_input", "popover", "spinner", "toast", "file_uploader", "multiselect", "radio",
               "subheader", "header", "title")


def _wrap(fn):
    def inner(*args, **kwargs):
        if lang() != "en":
            if args and isinstance(args[0], str):
                args = (t(args[0]),) + args[1:]
            for k in ("label", "help", "placeholder", "body"):
                if isinstance(kwargs.get(k), str):
                    kwargs[k] = t(kwargs[k])
        return fn(*args, **kwargs)
    inner.__wrapped__ = fn
    return inner


def t_html(markup: str) -> str:
    """Translate the plain-text nodes of an HTML snippet (exact dictionary matches only), so labels written inside markup follow the language."""
    if lang() == "en" or not isinstance(markup, str):
        return markup
    if "<" not in markup:
        return t(markup.strip()) if markup.strip() in TR else markup
    import re
    return re.sub(r">([^<>]+)<", lambda m: ">" + (m.group(1).replace(m.group(1).strip(), t(m.group(1).strip())) if m.group(1).strip() in TR else m.group(1)) + "<", markup)


def install() -> None:
    """Translate widget labels, captions and messages everywhere without touching each call site (exact-match only: user data is never changed)."""
    global _WRAPPED
    if _WRAPPED:
        return
    _WRAPPED = True
    for name in _TEXT_FUNCS:
        if hasattr(st, name):
            setattr(st, name, _wrap(getattr(st, name)))
    real_md = st.markdown
    st.markdown = lambda body, *a, **k: real_md(t_html(body), *a, **k)
    real_tabs = st.tabs
    st.tabs = lambda labels, *a, **k: real_tabs([t(x) if isinstance(x, str) else x for x in labels], *a, **k)
