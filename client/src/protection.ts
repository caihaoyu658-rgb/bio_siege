import specs from '../../shared/protection.json'

export type Armor = keyof typeof specs
export const armorSpecs = specs

export interface Protection {
  bioSuit: boolean
  armor: Armor
}
