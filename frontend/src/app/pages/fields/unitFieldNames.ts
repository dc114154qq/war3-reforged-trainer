import type { UiLanguage } from '../../../lib/types'

// Names of the native unit fields, by field code. The game data gives an English World Editor
// name for most of them (labelEn) but no French one: the French World Editor keeps English
// names. Weapon fields are written for attack 1 and renumbered for attack 2.

/** English names for the fields the World Editor does not name (runtime-only fields). */
const ENGLISH: Record<string, string> = {
  uagm: 'Agility (permanent)', uinm: 'Intelligence (permanent)', ustm: 'Strength (permanent)',
  uagb: 'Agility (with bonus)', uinb: 'Intelligence (with bonus)', ustb: 'Strength (with bonus)',
  ucal: 'Tinting Color 4 (Alpha)', ufyh: 'Fly Height (current)', ufmh: 'Maximum Fly Height',
  urai: 'Raisable', udec: 'Decayable',
}

const FRENCH: Record<string, string> = {
  udty: 'Type de défense', uarm: 'Matériau de l’armure',
  ulfi: 'Vitesse de fondu d’entrée en boucle', ulfo: 'Vitesse de fondu de sortie en boucle',
  uagc: 'Agilité de départ', uinc: 'Intelligence de départ', ustc: 'Force de départ',
  uagm: 'Agilité (permanente)', uinm: 'Intelligence (permanente)', ustm: 'Force (permanente)',
  uagb: 'Agilité (avec bonus)', uinb: 'Intelligence (avec bonus)', ustb: 'Force (avec bonus)',
  ubdi: 'Prime en or – nombre de dés', ubba: 'Prime en or – base', ubsi: 'Prime en or – faces par dé',
  ulbd: 'Prime en bois – nombre de dés', ulba: 'Prime en bois – base', ulbs: 'Prime en bois – faces par dé',
  ulev: 'Niveau', ufor: 'Rang dans la formation', uori: 'Interpolation de l’orientation',
  uept: 'Élévation – points d’échantillonnage',
  uclr: 'Teinte 1 (rouge)', uclg: 'Teinte 2 (vert)', uclb: 'Teinte 3 (bleu)', ucal: 'Teinte 4 (opacité)',
  umvt: 'Type de déplacement', utar: 'Ciblé en tant que', utyp: 'Classification de l’unité',
  uhrt: 'Type de régénération des points de vie', upar: 'Placement empêché par',
  upra: 'Attribut principal', ustp: 'Force par niveau', uagp: 'Agilité par niveau', uinp: 'Intelligence par niveau',
  uhpr: 'Régénération des points de vie', umpr: 'Régénération du mana', udtm: 'Durée de la mort (secondes)',
  ufyh: 'Altitude de vol (actuelle)', ufmh: 'Altitude de vol maximale', umvr: 'Vitesse de rotation',
  uerd: 'Élévation – rayon d’échantillonnage', ufrd: 'Brouillard de guerre – rayon d’échantillonnage',
  umxp: 'Angle de tangage maximal (degrés)', umxr: 'Angle de roulis maximal (degrés)',
  usca: 'Échelle', urun: 'Animation – vitesse de course', ussc: 'Échelle de sélection',
  uslz: 'Cercle de sélection – hauteur', ushh: 'Ombre – hauteur', ushw: 'Ombre – largeur',
  ushx: 'Ombre – centre X', ushy: 'Ombre – centre Y', uwal: 'Animation – vitesse de marche',
  udfc: 'Armure de base', usir: 'Champ de vision (jour)', upri: 'Priorité',
  umvc: 'Vitesse de base', uocc: 'Hauteur d’occlusion', uhpc: 'Points de vie maximum (base)',
  umpc: 'Mana maximum', uacq: 'Portée d’acquisition',
  ucbs: 'Animation – fin du lancement de sort', ucpt: 'Animation – point de lancement de sort',
  uamn: 'Portée d’attaque minimale', urai: 'Peut être relevée', udec: 'Laisse un cadavre',
  ubdg: 'Est un bâtiment', ulos: 'Ligne de vue étendue',
  unbm: 'Bâtiment neutre – icône sur la mini-carte', uhhb: 'Héros – masquer l’icône de l’interface',
  uhhm: 'Héros – masquer sur la mini-carte', uhhd: 'Héros – masquer le message de mort',
  uhom: 'Masquer sur la mini-carte', uscb: 'Mise à l’échelle des projectiles',
  usew: 'Cercle de sélection sur l’eau', ushr: 'Ombre sur l’eau',
  uatg: 'Afficher les indicateurs air-sol', ufhp: 'Forcer l’affichage des points de vie du bâtiment',
  unam: 'Nom', upro: 'Noms propres', uubs: 'Texture au sol', ushu: 'Ombre (unité)',
  ua1d: 'Attaque 1 – dégâts, nombre de dés', ua1b: 'Attaque 1 – dégâts de base',
  ua1s: 'Attaque 1 – dégâts, faces par dé', utc1: 'Attaque 1 – nombre maximal de cibles',
  ua1t: 'Attaque 1 – type d’attaque', ucs1: 'Attaque 1 – son de l’arme',
  ua1p: 'Attaque 1 – cibles de la zone d’effet', ua1g: 'Attaque 1 – cibles autorisées',
  ubs1: 'Attaque 1 – animation, point de fin', udp1: 'Attaque 1 – animation, point d’impact',
  ua1c: 'Attaque 1 – temps de recharge', udl1: 'Attaque 1 – facteur de perte de dégâts',
  uhd1: 'Attaque 1 – facteur de dégâts moyens', uqd1: 'Attaque 1 – facteur de dégâts faibles',
  usd1: 'Attaque 1 – distance de propagation des dégâts', usr1: 'Attaque 1 – rayon de propagation des dégâts',
  ua1z: 'Attaque 1 – vitesse du projectile', uma1: 'Attaque 1 – arc du projectile',
  ua1f: 'Attaque 1 – zone d’effet (dégâts complets)', ua1h: 'Attaque 1 – zone d’effet (dégâts moyens)',
  ua1q: 'Attaque 1 – zone d’effet (dégâts faibles)', ua1r: 'Attaque 1 – portée',
  uwu1: 'Attaque 1 – afficher l’interface', uaen: 'Attaques activées',
  umh1: 'Attaque 1 – projectile à tête chercheuse', ua1m: 'Attaque 1 – modèle du projectile',
}

/**
 * The name of a unit field in English or French, numbered for its weapon. Returns undefined
 * when no name is known, so the caller can show the field constant instead.
 */
export function unitFieldName(code: string, labelEn: string, weapon: number, language: UiLanguage): string | undefined {
  const name = (language === 'fr' ? FRENCH[code] : undefined) ?? (labelEn || ENGLISH[code])
  if (!name || !weapon) return name
  const numbered = name.replace(/^(Attack|Attaque) 1\b/, `$1 ${weapon}`)
  return numbered === name && weapon > 1 ? `${name} (${weapon})` : numbered
}
