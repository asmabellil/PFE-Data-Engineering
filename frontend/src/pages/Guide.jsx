import { Link } from "react-router-dom";
import { useAuth } from "../context";
import Icon from "../components/Icon";

// Mode d'emploi : un parcours en quatre questions, chacune mène à la page qui y répond.
const STEPS = [
  {
    q: "Où regarder ?",
    icon: "globe",
    text: "Réglez d'abord les filtres du haut : pays, période et « Tech/Data seulement ». Ils s'appliquent au tableau de bord, aux offres, aux analyses et aux compétences.",
    to: "/", cta: "Tableau de bord",
  },
  {
    q: "Qui recrute, et pour quoi ?",
    icon: "briefcase",
    text: "Cherchez un poste ou une entreprise, puis cliquez sur une ligne : la fiche s'ouvre, avec le lien vers l'annonce d'origine.",
    to: "/offres", cta: "Offres d'emploi",
  },
  {
    q: "Qu'est-ce qui se vend ?",
    icon: "chart",
    text: "Analyses et Compétences montrent les contrats, les villes, les salaires et les technologies qui montent. Survolez un graphique pour lire le chiffre exact.",
    to: "/competences", cta: "Compétences",
  },
  {
    q: "Et moi, dans tout ça ?",
    icon: "sparkles",
    text: "Collez votre CV : vous obtenez les offres qui vous ressemblent et les technologies qui vous manquent. Testez aussi l'estimation de salaire.",
    to: "/ia", cta: "IA et matching",
  },
];

const HABITS = [
  ["calendar", "La date en bas du menu indique la dernière collecte : les chiffres datent de ce moment-là."],
  ["info", "Une estimation de salaire refusée n'est pas une panne : le modèle se tait quand il a vu trop peu d'offres comparables."],
  ["check", "Votre CV est analysé puis oublié, il n'est jamais enregistré."],
];

export default function Guide() {
  const { user } = useAuth();
  const analyst = ["analyst", "admin"].includes(user?.role);

  return (
    <>
      <div className="page-head">
        <h1>Mode d'emploi</h1>
        <p>Quatre questions, dans l'ordre. Comptez cinq minutes pour faire le tour.</p>
      </div>

      <ol className="guide-route">
        {STEPS.map((s, i) => (
          <li key={s.q} className="card guide-step">
            <span className="guide-num" aria-hidden>{i + 1}</span>
            <div className="guide-body">
              <h2><Icon name={s.icon} size={18} /> {s.q}</h2>
              <p>{s.text}</p>
              <Link to={s.to} className="guide-link">{s.cta} <Icon name="external" size={13} /></Link>
            </div>
          </li>
        ))}
      </ol>

      <section className="card guide-habits">
        <h2>Trois bons réflexes</h2>
        <ul>
          {HABITS.map(([icon, txt]) => <li key={txt}><Icon name={icon} size={16} /> <span>{txt}</span></li>)}
        </ul>
        {analyst && (
          <p className="muted small">
            Profil analyste : la page <Link to="/pipeline">Pipeline et qualité</Link> indique si la dernière collecte s'est bien passée
            et quels champs manquent, avant de vous fier à une tendance.
          </p>
        )}
      </section>
    </>
  );
}
