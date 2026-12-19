// Textele pentru paginile de contact. Cheile sunt cod; valorile sunt afișate utilizatorilor.
// Placeholderele dintre acolade ({max}, {min}, {email}, {count}) trebuie păstrate neschimbate.

export const CONTACT_PATHS = {
  hub: "/contact/",
  general: "/contact/mesaj/",
  report: "/contact/problema/",
  feedback: "/contact/sugestie/",
  station: "/contact/radio-nou/",
  announcement: "/contact/anunt/",
} as const;

export const CONTACT_COPY = {
  common: {
    backToHub: "Toate opțiunile de contact",
    optional: "(opțional)",
    send: "Trimite",
    sending: "Se trimite…",
    charCount: "{count}/{max}",
    yourDetails: "Datele tale de contact",
    yourDetailsHint: "Le folosim doar ca să-ți răspundem.",
    privacyPrefix: "Când trimiți mesajul, ești de acord să îl păstrăm ca să îți putem răspunde. Citește",
    privacyLink: "politica de confidențialitate",
    successTitle: "Mesaj trimis",
    successBody: "Îți mulțumim pentru mesaj. Îți vom răspunde cât mai curând la {email}.",
    successAgain: "Trimite un alt mesaj",
    successHome: "Înapoi la posturile de radio",
    errorBanner: "Verifică câmpurile marcate cu roșu.",
    rateLimited: "Ai trimis mai multe mesaje într-un timp scurt. Așteaptă câteva minute și încearcă din nou.",
    tooLarge: "Pozele ocupă prea mult spațiu. Încearcă din nou cu poze mai mici sau mai puține.",
    network: "Nu am putut trimite mesajul. Verifică conexiunea la internet și încearcă din nou.",
    server: "Nu am putut primi mesajul. Încearcă din nou peste câteva minute.",
    chooseOption: "Alege…",
  },
  contactFields: {
    name: { label: "Numele tău", placeholder: "Prenume și nume" },
    email: { label: "Adresa ta de e-mail", hint: "Îți vom răspunde aici.", placeholder: "nume@exemplu.ro" },
    phone: { label: "Telefon sau WhatsApp", hint: "Lasă-ne numărul dacă preferi să te sunăm sau să-ți scriem pe WhatsApp." },
  },
  images: {
    add: "Adaugă poze",
    addOne: "Adaugă o poză",
    remove: "Șterge poza",
    limit: "Cel mult {max} poze (JPG, PNG sau WebP).",
    limitOne: "O poză (JPG, PNG sau WebP).",
    processing: "Se pregătește poza…",
    dropHint: "sau trage pozele aici",
    dropHintOne: "sau trage poza aici",
    dropHere: "Lasă pozele aici",
  },
  errors: {
    required: "Completează acest câmp.",
    too_long: "Scurtează textul. Numărul maxim de caractere este {max}.",
    too_short: "Scrie cel puțin {min} caractere.",
    invalid_email: "Verifică adresa de e-mail. Ar trebui să arate ca nume@exemplu.ro.",
    invalid_url: "Verifică linkul. Poți scrie și o adresă simplă, cum ar fi radiocrestin.ro.",
    invalid_choice: "Alege una dintre opțiuni.",
    invalid_date: "Verifică ziua, luna și anul.",
    end_before_start: "Data de sfârșit trebuie să fie după data de început.",
    unknown_station: "Alege un post de radio din listă.",
    too_many_files: "Ai ales prea multe poze. Numărul maxim este {max}.",
    file_too_large: "Poza este prea mare. Alege una de cel mult 10 MB.",
    unsupported_image: "Nu putem folosi acest fișier. Alege o poză JPG, PNG sau WebP.",
    image_too_large_dimensions: "Poza este prea lată sau prea înaltă. Alege una mai mică.",
    need_website_or_listen_url: "Adaugă un link către site-ul postului sau către pagina unde îl poți asculta.",
    captcha_failed: "Confirmă că nu ești robot și încearcă din nou.",
  },
  hub: {
    seoTitle: "Contact | Radio Creștin",
    seoDescription:
      "Scrie echipei Radio Creștin. Trimite un mesaj, recomandă un post de radio creștin sau propune un anunț în aplicație și pe site.",
    eyebrow: "Contact",
    title: { before: "Cu ce te putem ", accent: "ajuta", after: "?" },
    intro: "Alege cum vrei să ne scrii. Durează doar câteva minute.",
    cardsHeading: "Opțiuni de contact",
    groups: { chat: "Preferi să vorbim?" },
    whatsappCard: { title: "Scrie-ne pe WhatsApp", text: "Trimite-ne un mesaj direct din WhatsApp." },
    cards: {
      general: { title: "Trimite-ne un mesaj", text: "Întrebări, idei sau o problemă cu aplicația ori cu un post de radio." },
      feedback: { title: "Propune o îmbunătățire", text: "Ce ai vrea să adăugăm sau să îmbunătățim?" },
      report: { title: "Semnalează o problemă la un post", text: "Postul nu pornește ori se aude prost? Ai găsit informații greșite?" },
      station: { title: "Recomandă un post de radio", text: "Lipsește un post creștin pe care îl asculți? Spune-ne despre el." },
      announcement: {
        title: "Propune un anunț",
        text: "Ai o veste de la postul tău sau de la biserică? Propune un anunț despre un eveniment sau o campanie.",
      },
    },
  },
  general: {
    seoTitle: "Trimite-ne un mesaj | Radio Creștin",
    seoDescription: "Scrie echipei Radio Creștin cu întrebări, sugestii sau probleme legate de aplicație ori de un post de radio.",
    title: "Trimite-ne un mesaj",
    intro: "Poți să ne pui o întrebare, să ne dai o idee sau să ne spui ce nu funcționează.",
    sections: { message: "Spune-ne mai multe" },
    fields: {
      message: { label: "Mesajul tău", placeholder: "Scrie mesajul aici…" },
      images: { label: "Capturi de ecran sau poze", hint: "Dacă ceva nu funcționează, o captură de ecran ne ajută mult." },
    },
  },
  report: {
    seoTitle: "Semnalează o problemă la un post de radio | Radio Creștin",
    seoDescription:
      "Un post nu pornește ori se aude prost? Ai găsit informații greșite pe Radio Creștin? Scrie-ne și vom verifica cât mai curând.",
    title: "Semnalează o problemă la un post",
    intro: "Spune-ne despre ce post este vorba și ce nu funcționează. Vom verifica cât de curând.",
    sections: { problem: "Problema" },
    fields: {
      station_slug: { label: "Despre ce post este vorba?", placeholder: "Alege postul" },
      problem: {
        label: "Ce nu funcționează?",
        options: {
          not_playing: "Nu pornește sau se oprește mereu",
          poor_quality: "Postul se aude prost",
          wrong_song_info: "Titlul melodiei sau numele artistului este greșit",
          wrong_details: "Am găsit o greșeală în numele, în sigla sau în descrierea postului",
          inappropriate_content: "Conținut care nu se potrivește unui post de radio creștin",
          other: "Altceva",
        },
      },
      message: {
        label: "Spune-ne mai multe",
        hint: "Când s-a întâmplat? Ce ai văzut sau auzit?",
        placeholder: "De azi-dimineață, postul se oprește după câteva secunde.",
      },
      images: { label: "Capturi de ecran", hint: "O captură de ecran ne ajută să înțelegem mai repede problema." },
    },
  },
  feedback: {
    seoTitle: "Propune o îmbunătățire | Radio Creștin",
    seoDescription:
      "Ai o idee pentru aplicația sau site-ul Radio Creștin? Propune o funcție nouă sau o îmbunătățire. Citim fiecare mesaj.",
    title: "Propune o îmbunătățire",
    intro: "Citim fiecare idee. Spune-ne ce ai vrea să găsești în Radio Creștin sau ce am putea face mai bine.",
    sections: { idea: "Ideea ta" },
    fields: {
      suggestion_type: {
        label: "Ce ai vrea să ne spui?",
        options: {
          feature: "O funcție nouă",
          improvement: "O îmbunătățire",
          bug: "Ceva nu funcționează bine",
          other: "Altceva",
        },
      },
      area: {
        label: "Unde?",
        options: {
          app: "În aplicația pentru telefon",
          website: "Pe site",
          car: "În mașină (Android Auto sau CarPlay)",
          tv: "Pe televizor",
          other: "În altă parte",
        },
      },
      message: {
        label: "Ideea ta",
        hint: "Povestește-ne cu cuvintele tale, așa cum i-ai explica unui prieten.",
        placeholder: "Aș vrea să pot alege postul meu preferat ca alarmă de dimineață.",
      },
      images: { label: "Capturi de ecran sau poze", hint: "Poți adăuga una dacă te ajută să-ți explici ideea." },
    },
  },
  station: {
    seoTitle: "Recomandă un post de radio creștin | Radio Creștin",
    seoDescription:
      "Recomandă un post de radio creștin pentru Radio Creștin. Spune-ne numele și site-ul, iar noi îl vom verifica și adăuga în aplicație și pe site.",
    title: "Recomandă un post de radio",
    intro:
      "Spune-ne ce post vrei să asculți. Ca să îl găsim, e suficient un link către site-ul lui. Îl vom verifica și îl vom adăuga.",
    sections: { station: "Despre post", extra: "Alte detalii" },
    fields: {
      station_name: { label: "Numele postului", placeholder: "Radio Vocea Evangheliei" },
      website: { label: "Site-ul postului", placeholder: "www.radio.ro", hint: "Adresa paginii oficiale a postului." },
      listen_url: {
        label: "Link pentru ascultare",
        hint: "Adaugă linkul către pagina unde asculți postul sau, dacă îl știi, linkul direct către transmisie.",
      },
      description: {
        label: "Scurtă descriere",
        hint: "Ce difuzează postul (muzică, predici, emisiuni) și de unde transmite?",
      },
      denomination: {
        label: "Cărei biserici sau confesiuni îi aparține postul?",
        options: {
          pentecostal: "Penticostal",
          baptist: "Baptist",
          brethren: "Creștini după Evanghelie",
          adventist: "Adventist",
          orthodox: "Ortodox",
          lords_army: "Oastea Domnului",
          roman_catholic: "Romano-catolic",
          greek_catholic: "Greco-catolic",
          reformed: "Reformat",
          lutheran: "Luteran",
          evangelical: "Biserica Evanghelică Română",
          nondenominational: "Interconfesional",
          other: "Altă confesiune",
          unknown: "Nu știu",
        },
      },
      denomination_other: { label: "Care anume?", placeholder: "Numele bisericii sau confesiunii" },
      mission: {
        label: "Care este misiunea postului?",
        hint: "De exemplu, vestirea Evangheliei, muzică de închinare, învățătură biblică sau slujirea unei biserici ori comunități locale.",
      },
      logo: { label: "Sigla postului", hint: "Cel mai bine se vede o imagine pătrată." },
      station_email: { label: "Adresa de e-mail a postului", hint: "Adresa la care poți scrie echipei postului." },
      facebook_url: { label: "Pagina de Facebook", placeholder: "https://facebook.com/..." },
      note: { label: "Ce ar mai fi bine să știm?" },
    },
  },
  announcement: {
    seoTitle: "Propune un anunț | Radio Creștin",
    seoDescription:
      "Propune un anunț pentru aplicația și site-ul Radio Creștin. Poate fi un eveniment, o campanie sau o veste de la postul tău ori de la biserică.",
    title: "Propune un anunț",
    intro:
      "Anunțurile apar într-un chenar mic în aplicația Radio Creștin și pe site. Trimite-ne detaliile și pregătim anunțul împreună.",
    sections: { what: "Despre anunț", when: "Când să apară?" },
    fields: {
      about: {
        label: "Despre ce este anunțul?",
        options: {
          station: "Despre ceva ce se întâmplă la un post de radio",
          general: "Despre un alt eveniment sau o altă veste",
        },
        optionHints: {
          station: "O emisiune nouă, o transmisie specială, un eveniment sau o campanie a postului.",
          general: "Un eveniment la biserică, un concert, o conferință sau o campanie.",
        },
      },
      station_slug: { label: "Ce post de radio?", placeholder: "Alege postul" },
      title: {
        label: "Titlu",
        hint: "Alege un titlu scurt și clar, ușor de citit în chenar.",
        placeholder: "Concert de Crăciun la Cluj",
      },
      summary: { label: "Text scurt", hint: "Una sau două propoziții care apar sub titlu." },
      details: {
        label: "Mai multe detalii",
        hint: "Pe pagina anunțului poți preciza programul, adresa și cum se poate participa.",
      },
      link: {
        label: "Link cu mai multe informații",
        hint: "Un site, un eveniment de pe Facebook sau un formular de înscriere.",
      },
      starts_on: { label: "De la", hint: "Lasă necompletat ca să apară imediat ce este gata." },
      ends_on: { label: "Până la", hint: "Lasă necompletat dacă nu are o dată de încheiere." },
      images: { label: "Poze", hint: "Un afiș sau o fotografie. Prima poză va fi coperta." },
    },
  },
};

export const STATION_REPORT_LINK = {
  prefix: "Nu funcționează ceva la acest post?",
  link: "Semnalează o problemă",
};
