export const CITIES = [
  'Bengaluru',
  'Mumbai',
  'Delhi',
  'Hyderabad',
  'Chennai',
  'Pune',
]

export const DIET_OPTIONS = [
  { value: 'veg', label: 'Veg', description: 'Pure vegetarian' },
  { value: 'jain', label: 'Jain', description: 'Strict Jain-friendly' },
  { value: 'eggetarian', label: 'Eggetarian', description: 'Veg + egg dishes' },
  { value: 'nonveg', label: 'Non-Veg', description: 'All cuisines' },
]

export const ALLERGEN_OPTIONS = [
  { value: 'peanut', label: 'Peanuts' },
  { value: 'dairy', label: 'Dairy' },
  { value: 'gluten', label: 'Gluten' },
  { value: 'tree_nut', label: 'Tree Nuts' },
  { value: 'soy', label: 'Soy' },
  { value: 'shellfish', label: 'Shellfish' },
  { value: 'egg', label: 'Egg' },
  { value: 'sesame', label: 'Sesame' },
]

export const DEMO_PROFILES = [
  {
    id: 'veg-peanut-blr',
    title: 'Veg + No Peanuts',
    subtitle: 'Bengaluru · ₹500 budget',
    badge: 'Veg',
    payload: {
      diet: 'veg',
      allergens: ['peanut'],
      city: 'Bengaluru',
      budget: 500,
    },
  },
  {
    id: 'jain-mumbai',
    title: 'Strict Jain Profile',
    subtitle: 'Mumbai · ₹600 budget',
    badge: 'Jain',
    payload: {
      diet: 'jain',
      allergens: [],
      city: 'Mumbai',
      budget: 600,
    },
  },
  {
    id: 'nonveg-dairy-hyd',
    title: 'Non-Veg + Dairy-Free',
    subtitle: 'Hyderabad · ₹750 budget',
    badge: 'Non-Veg',
    payload: {
      diet: 'nonveg',
      allergens: ['dairy'],
      city: 'Hyderabad',
      budget: 750,
    },
  },
]

const ALLERGEN_ALIASES = {
  peanuts: 'peanut',
  eggs: 'egg',
  nut: 'tree_nut',
  nuts: 'tree_nut',
  tree_nuts: 'tree_nut',
  'tree nuts': 'tree_nut',
  'tree nut': 'tree_nut',
}

export function normalizeAllergenKey(value) {
  const cleaned = String(value || '').trim().toLowerCase()
  return ALLERGEN_ALIASES[cleaned] || cleaned
}

export function formatAllergenLabel(value) {
  const canonical = normalizeAllergenKey(value)
  const match = ALLERGEN_OPTIONS.find((item) => item.value === canonical)
  if (match) return match.label
  return canonical.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function formatDietLabel(diet) {
  const match = DIET_OPTIONS.find((item) => item.value === diet)
  return match ? match.label : String(diet || 'Non-Veg')
}
