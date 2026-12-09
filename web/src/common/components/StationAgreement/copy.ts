// Textele paginii /acord-statie/<cod>/. Ne adresăm reprezentantului unei stații: cu „dumneavoastră”.
// Placeholderele dintre acolade ({station}, {date}, {email}, {name}, {version}, {max}) rămân neschimbate.
import type { FieldCopy } from "@/components/Contact/copyText";
import type { OwnerType } from "./fields";

export const AGREEMENT_PATHS = {
  terms: "/termeni-statii/",
  privacy: "/privacy-policy/",
} as const;

export const AGREEMENT_COPY = {
  eyebrow: "Datele stației",
  title: "Actualizați datele pentru {station}",
  intro:
    "{station} apare gratuit în Radio Creștin: pe site, în aplicațiile de telefon, pe Apple TV, Android TV și în mașină. " +
    "Vă rugăm să verificați datele stației, să completați ce lipsește și să bifați confirmările de la final. " +
    "Durează 2–3 minute.",
  answered: {
    accept: "Ultima actualizare: {date}. Puteți schimba datele oricând de aici.",
    decline: "Pe {date} ați cerut ca stația să nu mai apară în Radio Creștin.",
  },
  removal: {
    ask: "Nu mai doriți ca {station} să apară în Radio Creștin?",
    askLink: "Cereți scoaterea stației",
    title: "Scoaterea stației din Radio Creștin",
    intro: "Spuneți-ne cine face cererea. Scoatem stația de pe site și din aplicații în cel mult 7 zile.",
    back: "Vreau să rămână stația, înapoi la date",
  },
  sections: {
    station: { title: "Stația", hint: "Așa cum apare în Radio Creștin. Corectați ce nu este bine." },
    owner: { title: "Titularul stației", hint: "Cine deține stația și răspunde pentru ce difuzează." },
    representative: {
      title: "Reprezentantul",
      hint: "Persoana care răspunde în numele stației. Aici trimitem o copie a datelor.",
    },
    decline: { title: "Motivul", hint: "" },
    platforms: {
      title: "Unde apare stația",
      hint: "Bifați locurile unde doriți să apară stația. Le puteți schimba oricând din acest link.",
    },
    confirm: {
      title: "Confirmare",
      hint: "Ultimul pas. Detaliile sunt în Termenii pentru stații (versiunea {version}).",
    },
  },
  fields: {
    station_name: { label: "Numele stației" },
    station_website: { label: "Site-ul stației", placeholder: "radio-exemplu.ro" },
    station_email: { label: "Emailul public al stației", placeholder: "contact@radio-exemplu.ro" },
    stream_urls: {
      label: "Adresele fluxului audio",
      hint: "Câte una pe rând. Le-am completat cu ce redăm acum.",
    },
    owner_type: {
      label: "Titularul este",
      options: {
        company: "O firmă",
        organization: "O asociație, fundație sau biserică",
        individual: "O persoană fizică",
      },
      optionHints: {
        company: "SRL, SA, PFA, II…",
        organization: "ONG, cult, parohie…",
        individual: "Stația nu aparține unei organizații.",
      },
    },
    tax_id: { label: "CUI / CIF", placeholder: "RO12345678" },
    registration_number: {
      label: "Nr. de înregistrare",
      hint: "Registrul Comerțului sau Registrul asociațiilor și fundațiilor.",
    },
    country: { label: "Țara" },
    music_licences: {
      label: "Licențe pentru muzică",
      hint:
        "De exemplu: UCMR-ADA nr. …, CREDIDAM nr. …, UPFR nr. …, sau „difuzăm doar conținut propriu”. " +
        "Ne ajută să arătăm Apple că stația are drepturile necesare.",
    },
    representative_name: { label: "Numele complet", placeholder: "Prenume și nume" },
    representative_role: { label: "Calitatea", placeholder: "Director, administrator, președinte…" },
    representative_email: { label: "Email", placeholder: "nume@radio-exemplu.ro" },
    representative_phone: { label: "Telefon" },
    decline_reason: {
      label: "De ce nu doriți să apară stația?",
      hint: "Ne ajută să înțelegem. Puteți lăsa gol.",
    },
    signature: {
      label: "Numele dumneavoastră, ca semnătură",
      hint: "Ca mai sus: {name}.",
    },
    notes: { label: "Observații", hint: "Orice condiție sau precizare pentru noi." },
  } as Record<string, FieldCopy>,
  platformLabels: {
    web: "Site-ul radiocrestin.ro",
    ios: "iPhone și iPad",
    carplay: "CarPlay",
    android: "Android (telefon și tabletă)",
    android_auto: "Android Auto",
    apple_tv: "Apple TV",
    android_tv: "Android TV",
    desktop: "Calculator (Mac, Windows, Linux)",
  } as Record<string, string>,
  ownerFields: {
    legal_name: {
      company: "Denumirea firmei",
      organization: "Denumirea organizației",
      individual: "Numele complet al titularului",
    },
    address: {
      company: "Adresa sediului",
      organization: "Adresa sediului",
      individual: "Adresa de domiciliu",
    },
  } as Record<string, Record<OwnerType, string>>,
  submit: { accept: "Salvează datele", decline: "Cere scoaterea stației", sending: "Se trimite…" },
  afterSubmit: "Primiți o copie pe email. Puteți reveni oricând la acest link ca să actualizați datele.",
  privacy: {
    before:
      "Folosim datele doar pentru afișarea stației, pentru confirmările de mai sus și pentru a le arăta platformelor " +
      "de aplicații (Apple, Google). Citiți ",
    terms: "Termenii pentru stații",
    and: " și ",
    policy: "Politica de confidențialitate",
    after: ".",
  },
  success: {
    title: "Vă mulțumim!",
    accept: "Am salvat datele pentru {station}. V-am trimis o copie la {email}.",
    decline:
      "Am primit cererea. Vom scoate {station} de pe site și din aplicații în cel mult 7 zile. V-am trimis o confirmare la {email}.",
    change: "Modifică datele",
    home: "Mergi la Radio Creștin",
  },
  loading: "Se încarcă…",
  notFound: {
    title: "Linkul nu este valid",
    body: "Verificați că ați copiat tot linkul din email. Dacă tot nu merge, scrieți-ne la {email}.",
  },
  loadError: {
    title: "Nu am putut încărca formularul",
    retry: "Încearcă din nou",
  },
  banners: {
    invalid: "Vă rugăm să verificați câmpurile marcate cu roșu.",
    consents: "Vă rugăm să bifați confirmările de la final.",
    rate_limited: "Ați încercat de prea multe ori într-un timp scurt. Reveniți peste câteva minute.",
    not_found: "Linkul nu mai este valid. Scrieți-ne la {email} și vă trimitem altul.",
    network: "Nu am putut trimite. Verificați conexiunea la internet și încercați din nou.",
    server: "A apărut o problemă la noi. Vă rugăm să încercați din nou peste câteva minute.",
    too_large: "Textele sunt prea lungi. Scurtați observațiile și încercați din nou.",
  },
  errors: {
    required: "Vă rugăm să completați acest câmp.",
    too_long: "Vă rugăm să scrieți cel mult {max} caractere.",
    invalid_email: "Adresa de email nu pare corectă.",
    invalid_url: "Linkul nu pare corect, de exemplu: radio-exemplu.ro",
    invalid_choice: "Vă rugăm să alegeți una dintre variante.",
    signature_mismatch: "Scrieți același nume ca al reprezentantului de mai sus.",
    consent_required: "Bifați această confirmare.",
    platforms_required: "Alegeți cel puțin un loc. Dacă nu doriți să apară nicăieri, cereți scoaterea stației mai jos.",
  } as Record<string, string>,
  contactEmail: "contact@radiocrestin.ro",
};
