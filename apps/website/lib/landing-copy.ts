import type { LocalizedLanguage } from './locales'

interface LandingCopy {
  title: string
  description: string
  start: string
  docs: string
  install: string
  quickstart: string
  sections: readonly (readonly [string, string])[]
  contribute: string
}

export const landingCopy: Record<LocalizedLanguage, LandingCopy> = {
  it: {
    title: 'Il tuo secondo cervello, sul tuo filesystem',
    description:
      'Un vault di file Markdown e JSON, gestito da skill portabili con l’assistente AI e il modello che già usi.',
    start: 'Per iniziare',
    docs: 'Documentazione',
    install: 'Installa Gilberto',
    quickstart: 'Avvio rapido',
    sections: [
      [
        'Cos’è Gilberto',
        'Una raccolta personale di file per acquisire, organizzare e ritrovare ciò che sai. I file restano sul tuo dispositivo e puoi leggerli, modificarli e versionarli.',
      ],
      [
        'Filosofia',
        'Il vault funziona con il tuo assistente senza dipendere dalla CLI o dal repository durante l’uso quotidiano. Preferenze e procedure vivono in file modificabili.',
      ],
      [
        'Architettura',
        'Il repository distribuisce gli strumenti. Il vault privato contiene i tuoi contenuti, l’anatomia che li organizza e le skill disponibili per l’assistente.',
      ],
      [
        'Come funziona',
        'Acquisisci le fonti, organizza i contenuti, fai emergere ciò che conta, agisci dopo la conferma, rivedi e scegli il prossimo passo.',
      ],
      [
        'Casi d’uso',
        'Crea un vault, registra una fonte, aggiungi un tema o collega servizi come Google e Slack.',
      ],
      [
        'Open source',
        'Lo sviluppo è pubblico. Puoi leggere il codice, segnalare problemi o contribuire.',
      ],
    ],
    contribute: 'Contribuisci',
  },
  es: {
    title: 'Tu segundo cerebro, en tu sistema de archivos',
    description:
      'Un vault de archivos Markdown y JSON, gestionado por habilidades portátiles con el asistente de IA y el modelo que ya utilizas.',
    start: 'Primeros pasos',
    docs: 'Documentación',
    install: 'Instala Gilberto',
    quickstart: 'Inicio rápido',
    sections: [
      [
        'Qué es Gilberto',
        'Una colección de archivos personales para capturar, organizar y recuperar lo que sabes. Puedes leer, editar y versionar los archivos en tu equipo.',
      ],
      [
        'Filosofía',
        'Tu asistente puede usar el vault en el día a día sin depender de la CLI ni del repositorio. Las preferencias y los procedimientos se guardan en archivos editables.',
      ],
      [
        'Arquitectura',
        'El repositorio distribuye las herramientas. El vault privado contiene tus datos, la anatomía que los organiza y las habilidades del asistente.',
      ],
      [
        'Cómo funciona',
        'Captura fuentes, organiza el contenido, destaca lo importante, actúa con tu confirmación, revisa y decide el siguiente paso.',
      ],
      [
        'Casos de uso',
        'Crea un vault, registra una fuente, añade un tema o conecta servicios como Google y Slack.',
      ],
      [
        'Código abierto',
        'El desarrollo es público. Puedes consultar el código, informar de problemas o contribuir.',
      ],
    ],
    contribute: 'Contribuir',
  },
  de: {
    title: 'Dein zweites Gehirn auf deinem Dateisystem',
    description:
      'Ein Vault aus Markdown- und JSON-Dateien. Portable Skills arbeiten damit in dem KI-Assistenten und Modell, die du bereits nutzt.',
    start: 'Erste Schritte',
    docs: 'Dokumentation',
    install: 'Gilberto installieren',
    quickstart: 'Schnellstart',
    sections: [
      [
        'Was ist Gilberto?',
        'Eine persönliche Dateisammlung zum Erfassen, Ordnen und Wiederfinden von Wissen. Du kannst die Dateien lokal lesen, bearbeiten und versionieren.',
      ],
      [
        'Philosophie',
        'Im Alltag kann dein Assistent den Vault ohne CLI und Repository nutzen. Einstellungen und Abläufe stehen in Dateien, die du bearbeiten kannst.',
      ],
      [
        'Architektur',
        'Das Repository liefert die Werkzeuge. Dein privater Vault enthält deine Inhalte, ihre Organisationsstruktur und die Fähigkeiten des Assistenten.',
      ],
      [
        'So funktioniert es',
        'Erfasse Quellen, ordne Inhalte, hole Relevantes hervor, handle nach Bestätigung, prüfe die Ergebnisse und wähle den nächsten Schritt.',
      ],
      [
        'Anwendungsfälle',
        'Lege einen Vault an, registriere eine Quelle, füge ein Thema hinzu oder verbinde Dienste wie Google und Slack.',
      ],
      [
        'Open Source',
        'Die Entwicklung ist öffentlich. Du kannst den Code lesen, Fehler melden oder mitarbeiten.',
      ],
    ],
    contribute: 'Mitwirken',
  },
  fr: {
    title: 'Votre second cerveau sur votre système de fichiers',
    description:
      'Un espace de fichiers Markdown et JSON, géré par des compétences portables avec votre assistant IA et votre modèle habituels.',
    start: 'Premiers pas',
    docs: 'Documentation',
    install: 'Installer Gilberto',
    quickstart: 'Démarrage rapide',
    sections: [
      [
        'Qu’est-ce que Gilberto ?',
        'Une collection de fichiers personnels pour capturer, organiser et retrouver vos connaissances. Vous pouvez lire, modifier et versionner vos fichiers sur votre appareil.',
      ],
      [
        'Philosophie',
        'Votre assistant peut utiliser le vault au quotidien sans dépendre de la CLI ni du dépôt. Les préférences et les procédures restent dans des fichiers modifiables.',
      ],
      [
        'Architecture',
        'Le dépôt fournit les outils. Le vault privé contient vos données, la structure qui les organise et les compétences de l’assistant.',
      ],
      [
        'Fonctionnement',
        'Capturez les sources, organisez le contenu, faites ressortir ce qui compte, agissez après confirmation, puis choisissez la prochaine action.',
      ],
      [
        'Cas d’usage',
        'Créez un vault, ajoutez une source ou un thème, ou connectez des services tels que Google et Slack.',
      ],
      [
        'Open source',
        'Le développement est public. Consultez le code, signalez un problème ou contribuez.',
      ],
    ],
    contribute: 'Contribuer',
  },
}
