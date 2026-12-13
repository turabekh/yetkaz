export interface MappedIcon {
  cls: string
  content: string
}

const plainIconName = /^[a-z0-9]+(?:_[a-z0-9]+)*$/
const quasarPrefix = /^(?:o|r|s|sym_o|sym_r|sym_s)_/

export function outlinedIcon(name: string): MappedIcon | undefined {
  if (!plainIconName.test(name) || quasarPrefix.test(name)) return undefined
  return { cls: 'material-icons-outlined', content: name }
}
