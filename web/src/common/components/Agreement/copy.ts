// Textele paginilor /actualizare-radio/… (stații) și /actualizare-producator/… (producători de muzică).
// Ne adresăm reprezentantului: cu „dumneavoastră”. Placeholderele dintre acolade ({name}, {date}, {email},
// {max}) rămân neschimbate. KIND_COPY are ce diferă între o stație și un producător; restul e comun.
import { CONTACT_COPY } from "@/components/Contact/copy";
import type { FieldCopy } from "@/components/Contact/copyText";
import type { Kind, OwnerType } from "./fields";

export const PRIVACY_PATH = "/privacy-policy/";

export const KIND_COPY = {
  station: {
    termsPath: "/termeni-statii/",
    termsName: "Termenii pentru stații",
    eyebrow: "Datele stației",
    title: "Actualizare date {name}",
    intro:
      "Radio Creștin redă gratuit fluxul live al stației {name}, pe site și în aplicații. " +
      "Vă rugăm să verificați datele și să le actualizați dacă este nevoie. La final, bifați cele două confirmări. " +
      "Formularul durează 2–3 minute.",
    declined: "Pe {date} ați cerut scoaterea stației din Radio Creștin.",
    removal: {
      ask: "Doriți să scoatem stația {name} din Radio Creștin?",
      askLink: "Cereți scoaterea",
      title: "Cerere de scoatere",
      intro: "Spuneți-ne cine trimite cererea. Scoatem stația de pe site și din aplicații în cel mult 7 zile.",
      back: "Reveniți la formularul de actualizare",
    },
    subject: { title: "Stația", hint: "Verificați numele, sigla, datele de contact publice și adresa fluxului." },
    ownerHint: "Persoana sau organizația care deține stația și răspunde pentru emisia ei.",
    representativeHint: "Persoana care completează formularul în numele stației. Îi trimitem o copie a datelor.",
    fields: {
      name: { label: "Numele stației" },
      website: { label: "Site-ul stației", placeholder: "radio-exemplu.ro" },
      public_email: { label: "Emailul public al stației", placeholder: "contact@radio-exemplu.ro" },
      rights_info: {
        label: "Drepturi și licențe",
        hint:
          "De exemplu: UCMR-ADA nr. …, CREDIDAM nr. …, UPFR nr. … sau „difuzăm doar conținut propriu”. " +
          "Aceste informații ne ajută să dovedim că stația are drepturile necesare pentru fluxul live.",
      },
      decline_reason: { label: "Motivul cererii", hint: "Dacă doriți, ne puteți spune de ce." },
    } as Record<string, FieldCopy>,
    individualHint: "Titularul este o persoană fizică.",
    submitDecline: "Trimiteți cererea",
    successDecline:
      "Am primit cererea. Scoatem stația {name} de pe site și din aplicații în cel mult 7 zile. V-am trimis confirmarea la {email}.",
  },
  producer: {
    termsPath: "/termeni-producatori/",
    termsName: "Termenii pentru producători",
    eyebrow: "Datele producătorului",
    title: "Actualizare date {name}",
    intro:
      "Pregătim secțiunea de muzică la cerere din Radio Creștin și am dori să includem melodiile dumneavoastră. " +
      "Vă rugăm să verificați datele, să ne spuneți unde găsim melodiile și să bifați confirmările de la final. " +
      "Formularul durează 2–3 minute.",
    declined: "Pe {date} ne-ați spus că nu doriți includerea melodiilor în Radio Creștin.",
    removal: {
      ask: "Doriți să retrageți melodiile {name} din Radio Creștin?",
      askLink: "Cereți retragerea",
      title: "Cerere de retragere",
      intro: "Spuneți-ne cine trimite cererea. Dacă unele melodii sunt deja disponibile, le scoatem în cel mult 7 zile.",
      back: "Reveniți la formularul de actualizare",
    },
    subject: { title: "Artistul sau producătorul", hint: "Numele sub care sunt cunoscute melodiile." },
    ownerHint: "Persoana sau organizația care deține drepturile asupra melodiilor.",
    representativeHint: "Persoana care completează formularul în numele producătorului. Îi trimitem o copie a datelor.",
    fields: {
      name: { label: "Numele artistului, formației sau producătorului" },
      website: { label: "Site sau pagină", placeholder: "artist-exemplu.ro" },
      public_email: { label: "Email public", placeholder: "contact@artist-exemplu.ro" },
      catalogue: {
        label: "Unde găsim melodiile",
        hint:
          "Adăugați linkuri către albume, un canal YouTube sau un dosar cu fișiere, ori scrieți o listă de melodii. " +
          "Puneți câte un link sau o melodie pe rând. Puteți scrie și „vi le trimit pe email”.",
      },
      rights_info: {
        label: "Drepturi și licențe",
        hint:
          "De exemplu: „melodiile sunt compoziții proprii” sau „avem licențe de la UCMR-ADA, CREDIDAM ori UPFR”. " +
          "Aceste informații ne ajută să dovedim că aveți drepturile necesare.",
      },
      decline_reason: { label: "Motivul cererii", hint: "Dacă doriți, ne puteți spune de ce." },
    } as Record<string, FieldCopy>,
    individualHint: "Titularul este o persoană fizică.",
    submitDecline: "Trimiteți răspunsul",
    successDecline:
      "Am primit răspunsul. Nu vom include melodiile {name}; pe cele disponibile deja le scoatem în cel mult 7 zile. " +
      "V-am trimis confirmarea la {email}.",
  },
} satisfies Record<Kind, unknown>;

export const AGREEMENT_COPY = {
  answeredAccept:
    "Date actualizate la {date}. Le puteți schimba oricând aici. Din motive de confidențialitate, nu mai " +
    "afișăm datele titularului și ale reprezentantului: completați-le din nou când actualizați.",
  sections: {
    owner: { title: "Titularul" },
    representative: { title: "Reprezentantul" },
    decline: { title: "Cerere de scoatere", hint: "" },
    confirm: { title: "Confirmări", hint: "Bifați confirmările. Mai multe detalii găsiți în {terms}." },
  },
  fields: {
    phone: {
      label: "Telefonul stației",
      hint: "Numărul la care vă pot suna ascultătorii.",
      placeholder: "0264 123 456",
    },
    // Its "same as the phone" box stands where a hint would (WhatsAppField).
    whatsapp: { label: "WhatsApp", placeholder: "0712 345 678" },
    facebook: { label: "Pagina de Facebook", placeholder: "facebook.com/radio-exemplu" },
    stream_url: {
      label: "Adresa fluxului live",
      hint: "Adresa de la care redăm stația. Apăsați butonul de redare ca s-o ascultați.",
      placeholder: "https://stream.radio-exemplu.ro/live",
    },
    owner_type: {
      label: "Tipul titularului",
      options: {
        company: "O firmă",
        organization: "O asociație, fundație sau biserică",
        individual: "O persoană fizică",
      },
      optionHints: {
        company: "SRL, SA, PFA, II…",
        organization: "ONG, cult, parohie…",
      },
    },
    tax_id: { label: "CUI / CIF", placeholder: "RO12345678" },
    registration_number: {
      label: "Nr. de înregistrare",
      hint: "Numărul din Registrul Comerțului sau din Registrul asociațiilor și fundațiilor.",
    },
    country: { label: "Țara" },
    representative_name: { label: "Numele complet", placeholder: "Prenume și nume" },
    representative_role: { label: "Funcția", placeholder: "Director, administrator, președinte…" },
    representative_email: { label: "Email", placeholder: "nume@exemplu.ro" },
    representative_phone: { label: "Telefon" },
    notes: { label: "Observații", hint: "Adăugați orice precizare pentru noi. Puteți lăsa câmpul gol." },
  } as Record<string, FieldCopy>,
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
  whatsappSame: "Același număr ca telefonul stației",
  submit: { accept: "Salvați datele", sending: "Se trimit…" },
  afterSubmit: "Vă trimitem o copie pe email. Puteți reveni oricând la acest link pentru a actualiza datele.",
  privacy: { policy: "Politica de confidențialitate" },
  success: {
    title: "Vă mulțumim!",
    accept:
      "Am primit actualizările pentru {name}. Le verificăm înainte să apară pe site și în aplicații. " +
      "V-am trimis o copie la {email}.",
    change: "Schimbați datele",
    home: "Deschideți Radio Creștin",
  },
  loading: "Se încarcă…",
  notFound: {
    title: "Link nevalid",
    body: "Verificați dacă ați copiat linkul complet din email. Dacă problema persistă, scrieți-ne la {email}.",
  },
  loadError: {
    title: "Formularul nu s-a putut încărca",
    retry: "Încercați din nou",
  },
  banners: {
    invalid: "Verificați câmpurile marcate cu roșu.",
    consents: "Bifați cele două confirmări de la final.",
    rate_limited: "Ați încercat de prea multe ori într-un timp scurt. Încercați din nou peste câteva minute.",
    not_found: "Linkul nu mai este valid. Scrieți-ne la {email} și vă trimitem altul.",
    network: "Nu am putut trimite formularul. Verificați conexiunea la internet și încercați din nou.",
    server: "A apărut o problemă. Încercați din nou peste câteva minute.",
    too_large: "Unele texte sunt prea lungi. Scurtați observațiile și încercați din nou.",
  },
  errors: {
    required: "Completați acest câmp.",
    too_long: "Scrieți cel mult {max} de caractere.",
    invalid_email: "Verificați adresa de email.",
    invalid_url: "Verificați adresa, de exemplu: exemplu.ro",
    invalid_phone: "Verificați numărul de telefon, de exemplu: 0712 345 678",
    invalid_facebook: "Scrieți adresa paginii de Facebook, de exemplu: facebook.com/radio-exemplu",
    invalid_stream_url: "Scrieți adresa web a fluxului, de exemplu: https://stream.radio-exemplu.ro/live",
    invalid_choice: "Alegeți una dintre variante.",
    consent_required: "Bifați această căsuță.",
    invalid_image: "Alegeți un fișier imagine, de exemplu PNG, JPG sau WebP.",
    too_small: "Imaginea trebuie să aibă cel puțin 200 × 200 px.",
    too_large: "Imaginea depășește limita de 10 MB. Alegeți un fișier mai mic.",
    // A station to add (the contact form's checks).
    need_website_or_listen_url: "Completați cel puțin site-ul stației sau adresa fluxului.",
    unsupported_image: "Nu putem folosi acest fișier. Alegeți o imagine JPG, PNG sau WebP.",
    file_too_large: "Imaginea este prea mare (cel mult 10 MB).",
    image_too_large_dimensions: "Imaginea are dimensiuni prea mari. Alegeți una mai mică.",
    too_many_files: "Puteți adăuga o singură imagine.",
  } as Record<string, string>,
  contactEmail: "contact@radiocrestin.ro",
};

/** The stream address's play button and the check that runs 3 s after the typing stops. */
export const STREAM_COPY = {
  play: "Ascultați fluxul",
  stop: "Opriți",
  status: {
    checking: "Verificăm adresa…",
    ok: "Fluxul funcționează.",
    failed: "Nu am putut reda fluxul de la această adresă. Verificați adresa.",
    insecure: "Adresa începe cu http://, iar browserul nu o poate reda pe această pagină. O verificăm noi după salvare.",
    loading: "Se încarcă fluxul…",
    playing: "Se aude fluxul.",
  },
};

/** The logo (a station) or the picture (a producer) at the top of the first section, and its editor. */
export const ARTWORK_COPY = {
  station: {
    title: "Sigla stației",
    statusCurrent: "Aceasta este sigla afișată pentru {name} în aplicații.",
    statusNone: "Încă nu avem o siglă pentru {name}. Încărcați una.",
    statusPending: "Am primit sigla nouă. O verificăm înainte s-o afișăm în aplicații.",
    statusNew: "Sigla nouă se trimite odată cu formularul. O verificăm înainte s-o afișăm în aplicații.",
    upload: "Încărcați sigla",
    replace: "Alegeți altă siglă",
    discard: "Renunțați la sigla nouă",
    viewLabel: "Vedeți sau editați sigla",
    editorTitle: "Sigla stației {name}",
  },
  producer: {
    title: "Imaginea artistului",
    statusCurrent: "Aceasta este imaginea afișată pentru {name} în aplicații.",
    statusNone: "Încă nu avem o imagine pentru {name}. Încărcați una.",
    statusPending: "Am primit imaginea nouă. O verificăm înainte s-o afișăm în aplicații.",
    statusNew: "Imaginea nouă se trimite odată cu formularul. O verificăm înainte s-o afișăm în aplicații.",
    upload: "Încărcați o imagine",
    replace: "Alegeți altă imagine",
    discard: "Renunțați la imaginea nouă",
    viewLabel: "Vedeți sau editați imaginea",
    editorTitle: "Imaginea pentru {name}",
  },
  edit: "Editați",
  editorHint: "Trageți imaginea în pătrat pentru a o încadra. În aplicații, colțurile apar rotunjite.",
  opening: "Se pregătește imaginea…",
  openFailed: "Nu am putut deschide imaginea. Încercați alt fișier.",
  canvasLabel: "Previzualizarea imaginii. Trageți-o sau mutați-o cu săgețile.",
  zoom: "Mărire",
  rotate: "Rotire",
  background: "Fundal:",
  backgrounds: { transparent: "Transparent", white: "Alb", black: "Negru" },
  cancel: "Anulați",
  use: "Folosiți imaginea",
  problems: {
    not_image: "Alegeți o imagine PNG, JPG sau WebP.",
    too_large: "Imaginea depășește limita de 20 MB. Alegeți un fișier mai mic.",
    too_small: "Alegeți o imagine de cel puțin {min} × {min} px.",
  },
};

/** A field's label and hints for this kind: the kind's own wording first, then the shared one. */
export function fieldCopyFor(kind: Kind, name: string): FieldCopy {
  const shared = AGREEMENT_COPY.fields[name];
  const own = KIND_COPY[kind].fields[name];
  if (name === "owner_type" && shared) {
    return { ...shared, optionHints: { ...shared.optionHints, individual: KIND_COPY[kind].individualHint } };
  }
  return own ?? shared ?? { label: name };
}

/** "o stație", "3 stații", "20 de stații": a number of stations, as Romanian says it. */
export function stationCount(count: number): string {
  if (count === 1) return "o stație";
  const lastTwo = count % 100;
  return count >= 20 && (lastTwo === 0 || lastTwo >= 20) ? `${count} de stații` : `${count} stații`;
}

/** One text for an owner with one station, another for several. */
export type ByCount = { one: string; many: string };
export const byCount = (texts: ByCount, count: number) => (count === 1 ? texts.one : texts.many);

/**
 * A station owner's page (one form for the owner and all its stations): what differs from a single station's.
 * Placeholders: {name} the owner's name, {station} its only station's name, {count} stationCount(…).
 */
export const OWNER_COPY = {
  eyebrow: { one: "Datele stației", many: "Datele stațiilor" },
  title: "Actualizare date {name}",
  intro: {
    one:
      "Radio Creștin redă gratuit fluxul live al stației {station}, pe site și în aplicații. " +
      "Vă rugăm să verificați datele și să le actualizați dacă este nevoie. La final, bifați cele două confirmări. " +
      "Formularul durează 2–3 minute.",
    many:
      "{name} are {count} în Radio Creștin. Le redăm gratuit fluxul live, pe site și în aplicații. " +
      "Vă rugăm să verificați datele fiecărei stații și să le actualizați dacă este nevoie. " +
      "La final, bifați cele două confirmări. Formularul durează câteva minute.",
  },
  declined: {
    one: "Pe {date} ați cerut scoaterea stației din Radio Creștin.",
    many: "Pe {date} ați cerut scoaterea stațiilor din Radio Creștin.",
  },
  sections: {
    owner: {
      one: "Persoana sau organizația care deține stația și răspunde pentru emisia ei.",
      many: "Persoana sau organizația care deține stațiile și răspunde pentru emisia lor.",
    },
    contacts: {
      title: "Datele de contact publice",
      hint: {
        one: "Ascultătorii vă pot scrie sau suna la aceste date. Le afișăm la stație, pe site și în aplicații.",
        many:
          "Ascultătorii vă pot scrie sau suna la aceste date. Le afișăm pe site și în aplicații, la fiecare stație " +
          "care nu are datele ei.",
      },
    },
    stations: {
      title: { one: "Stația", many: "Stațiile" },
      hint: {
        one: "Verificați numele, sigla, site-ul și adresa fluxului.",
        many: "Verificați datele fiecărei stații: numele, sigla, site-ul și adresa fluxului. Apăsați pe o stație ca s-o deschideți.",
      },
    },
    representative: "Persoana care completează formularul în numele titularului. Îi trimitem o copie a datelor.",
  },
  contactFields: {
    public_email: { label: "Emailul public", placeholder: "contact@radio-exemplu.ro" },
    phone: { label: "Telefonul", hint: "Numărul la care vă pot suna ascultătorii.", placeholder: "0264 123 456" },
    whatsapp: { label: "WhatsApp", placeholder: "0712 345 678" },
  } as Record<string, FieldCopy>,
  whatsappSame: "Același număr ca telefonul",
  ownContacts: {
    label: "Această stație are alt email sau alt telefon",
    hint: "Altfel, ascultătorii ei văd datele de contact publice ale titularului.",
  },
  card: { hasErrors: "Verificați câmpurile marcate" },
  newStations: {
    ask: "Aveți și alte stații care nu sunt încă în Radio Creștin? Adăugați-le aici. Le verificăm înainte să apară pe site și în aplicații.",
    add: "Adăugați încă o stație",
    title: "Stație nouă",
    remove: "Renunțați",
    removeLabel: "Renunțați la stația nouă {name}",
    extra: "Alte detalii",
    full: "Ați ajuns la numărul maxim de stații noi într-un formular. Pentru altele, scrieți-ne la {email}.",
  },
  removal: {
    ask: {
      one: "Doriți să scoatem stația {station} din Radio Creștin?",
      many: "Doriți să scoatem toate cele {count} din Radio Creștin?",
    },
    intro: {
      one: "Spuneți-ne cine trimite cererea. Scoatem stația de pe site și din aplicații în cel mult 7 zile.",
      many: "Spuneți-ne cine trimite cererea. Scoatem toate cele {count} de pe site și din aplicații în cel mult 7 zile.",
    },
  },
  successDecline: {
    one: "Am primit cererea. Scoatem stația {station} de pe site și din aplicații în cel mult 7 zile. V-am trimis confirmarea la {email}.",
    many:
      "Am primit cererea. Scoatem toate cele {count} de pe site și din aplicații în cel mult 7 zile. " +
      "V-am trimis confirmarea la {email}.",
  },
};

/** A station to add, on an owner's page: the contact form's new-station fields (NEW_STATION_SECTIONS). */
export const NEW_STATION_COPY: Record<string, FieldCopy> = {
  station_name: { label: "Numele stației", placeholder: "de exemplu, Radio Vocea Evangheliei" },
  website: { label: "Site-ul stației", placeholder: "radio-exemplu.ro" },
  listen_url: {
    label: "Adresa fluxului live",
    hint: "Sau pagina de pe care se poate asculta. Completați cel puțin una: site-ul sau adresa.",
    placeholder: "https://stream.radio-exemplu.ro/live",
  },
  description: { label: "Scurtă descriere", hint: "Ce transmite stația (muzică, predici, emisiuni) și de unde." },
  denomination: {
    label: "Cărei biserici sau confesiuni aparține stația?",
    placeholder: "Alegeți…",
    options: CONTACT_COPY.station.fields.denomination.options,
  },
  denomination_other: { label: "Care anume?", placeholder: "Numele bisericii sau confesiunii" },
  mission: {
    label: "Misiunea stației",
    hint: "De exemplu: vestirea Evangheliei, muzică de închinare, învățătură biblică sau slujirea unei biserici ori comunități locale.",
  },
  logo: { label: "Sigla stației", hint: "Cel mai bine se vede o imagine pătrată." },
  station_email: { label: "Emailul stației", hint: "Dacă diferă de emailul public al titularului." },
  facebook_url: { label: "Pagina de Facebook", placeholder: "facebook.com/radio-exemplu" },
  note: { label: "Alte informații utile", hint: "Orice ne ajută să adăugăm stația." },
};

/** The logo picker of a station to add. */
export const NEW_STATION_IMAGE_COPY: typeof CONTACT_COPY.images = {
  add: "Adăugați imagini",
  addOne: "Adăugați sigla",
  remove: "Ștergeți sigla",
  limit: "Cel mult {max} imagini (JPG, PNG sau WebP).",
  limitOne: "O imagine JPG, PNG sau WebP.",
  processing: "Se pregătește imaginea…",
  dropHint: "sau trageți imaginile aici",
  dropHintOne: "sau trageți imaginea aici",
  dropHere: "Lăsați imaginea aici",
};
