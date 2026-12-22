/** Interface language: Chinese (the source text), English or French. */
export type UiLanguage = 'zh' | 'en' | 'fr';

export interface SystemStatus {
  appVersion: string;
  edition: string;
  connected: boolean;
  connectionId?: string;
  pid: number | null;
  gameVersion: string | null;
  adapterProfile: string | null;
  bridgeProfile: number;
  hotkeysEnabled: boolean;
  statusMessage: string;
  language: UiLanguage;
}

export interface ResourceGroup {
  _iid: string;
  group: string;
  gold: number | string;
  lumber: number | string;
  food: number | string;
  gold_address: string;
  lumber_address: string;
  source: string;
}

export interface ResourceSnapshot {
  selectedGroup: string;
  current: {
    gold: string;
    lumber: string;
    food: string;
    foodCap: string;
  };
  targets: {
    gold: string;
    lumber: string;
    foodUsed: string;
    foodCap: string;
  };
  delta: string;
  groups: ResourceGroup[];
}

export interface GoldMineData {
  scope: 'selected' | 'world';
  action: number;
  count: number;
  visited: number;
  ignored: number;
  changed: number;
  unchanged: number;
  failed: number;
  uncertain: number;
  rows: { handle: string; rawcode: string; kind: string; owner: number; before: number; after: number;
          status: string; error: number; x: number; y: number }[];
}

export interface UnitFieldRow {
  _iid: string;
  category: string;
  label: string;
  value: string;
  type: string;
  address: string;
  note: string;
}

export interface CandidateUnit {
  _iid: string;
  index: string;
  confidence: string;
  hp: string;
  mp: string;
  position: string;
  evidence: string;
  components: string;
  inventory: string;
  handle: string;
  owner: string;
  unit: string;
}

export interface SelectedUnitData {
  hasSelection: boolean;
  unitTypeId: string;
  identity: string | null;
  hp: {
    current: string;
    max: string;
    regen: string;
    target: string;
    regenTarget: string;
  };
  mp: {
    current: string;
    max: string;
    regen: string;
    target: string;
    regenTarget: string;
  };
  position: {
    xCurrent: string;
    yCurrent: string;
    xTarget: string;
    yTarget: string;
  };
  fields: UnitFieldRow[];
}

export interface LockItem {
  _iid: string;
  scope: string;
  label: string;
  value: string;
}

export interface AbilityFieldRow {
  searchText?: string;
  _iid: string;
  field: string;
  type: string;
  scope: string;
  name: string;
  value: string;
  status: string;
}

export interface AbilityFieldsData {
  summary: string;
  detail: string;
  rows: AbilityFieldRow[];
}

export interface ItemFieldRow {
  searchText?: string;
  editable?: boolean;
  ability?: string;
  effectClass?: string;
  scope?: string;
  note?: string;
  _iid: string;
  field: string;
  type: string;
  name: string;
  value: string;
  status: string;
}

export interface ItemFieldsData {
  summary: string;
  detail: string;
  rows: ItemFieldRow[];
}

export interface BagItemRow {
  _iid: string;
  slot: string;
  rawcode: string;
  charges: string;
  handle: string;
}

export interface EquipmentItemRow {
  _iid: string;
  slot: string;
  rawcode: string;
  type: string;
  charges: string;
  handle: string;
}

export interface TalentRow {
  _iid: string;
  hero: string;
  tier: string;
  choices: string;
  choiceCodes?: string[];
  selected: string;
}

export interface ExtensionsSnapshot {
  status: string;
  bag: BagItemRow[];
  equipment: EquipmentItemRow[];
  talents: TalentRow[];
  officialBackpacks: string[];
  currentBackpackChoice: string;
  loadoutName: string;
  loadoutNames?: string[];
  currentLoadoutChoice?: string;
  talentChoices?: string[];
  /** Names and tooltips of the official talent choices in the interface language, by rawcode. */
  talentNames?: Record<string, { name: string; description: string }>;
  selectedTalentIid?: string;
  currentTalentChoice?: string;
  loadoutWarnings?: Record<string, unknown>;
  loadoutBackpackCounts?: Record<string, number>;
}

export interface ArtifactPlanData {
  codes: string[];
  isDefault: boolean;
  defaultCodes: string[];
}

export interface HotkeyItem {
  name: string;
  label: string;
  key: string;
  enabled: boolean;
  paramKey: string | null;
  paramLabel: string | null;
  paramValue: string | null;
  isDangerous: boolean;
  category: 'general' | 'stats' | 'fullscreen' | 'combat' | 'world';
}

export interface CatalogItemRow {
  description: string;
  descriptionSource: string;
  descriptionPartial: boolean;
  rawcode: string;
  name_zh: string;
  name_en: string;
  /** French game name, sent only when the interface is in French. */
  name_fr?: string;
  category: string;
  /** Upgrades only: the editor's maximum level, when the catalogue records it. */
  maxLevel?: number | null;
}

export interface CatalogSearchData {
  kind: string;
  totalCount: number;
  matchCount: number;
  rows: CatalogItemRow[];
}

export interface Equipment3Row {
  name: string;
  code: string;
  description: string;
}

export interface Equipment3SearchData {
  totalCount: number;
  matchCount: number;
  rows: Equipment3Row[];
}

export interface HeroSkillRow {
  hero: string;
  /** Unit code of the hero; stable across interface languages. */
  unitCode?: string;
  name: string;
  code: string;
  levels: string;
  description: string;
}

/** A hero of the 3.0 skill catalog: filter value (unit code) and name in the interface language. */
export interface HeroOption {
  code: string;
  name: string;
}

export interface HeroSkillsSearchData {
  heroes: string[];
  heroOptions?: HeroOption[];
  totalCount: number;
  matchCount: number;
  rows: HeroSkillRow[];
}

export interface ArchiveRow {
  scope: string;
  key: string;
  type: string;
  value: string;
}

export interface RpgCodeRow {
  kind: string;
  code: string;
  source: string;
}
/** Editor unit fields read through the identity-bound native service. */
export interface NativeUnitField {
  key: string
  code: string
  constant: string
  kind: 'integer' | 'real' | 'boolean' | 'string'
  weapon: number
  label: string
  labelEn: string
  category: string
  writable: boolean
  value: number | boolean | string | null
  note: string
}

export interface NativeUnitFieldsData {
  success: boolean
  rawcode: number
  unitCode: string
  identity: string
  rows: NativeUnitField[]
}
