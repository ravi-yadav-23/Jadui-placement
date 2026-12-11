/** Display names for planner data. */

export const SUBJECTS: Record<string, string> = {
  dsa: 'DSA', os: 'OS', dbms: 'DBMS', cn: 'Networks', oop: 'OOP', lld: 'LLD', hld: 'System design',
  projects: 'Projects', aptitude: 'Aptitude', practice: 'Interview practice', role: 'Role skills', core: 'Core (ECE/EEE)',
}
export const subjectLabel = (s: string) => SUBJECTS[s] ?? s

export const KINDS: Record<string, string> = {
  learn: 'Learn', practice: 'Practice', review: 'Review', project: 'Project', mock: 'Mock interview', checkpoint: 'Checkpoint',
}

export const PHASE_HINT: Record<string, string> = {
  Foundation: 'Prerequisites and basics',
  Core: 'Main topics, all subjects interleaved',
  Advanced: 'Harder patterns, design, project polish',
  'Final revision and mocks': 'No new topics: timed practice and mocks',
}

export const LANGUAGES = { cpp: 'C++', java: 'Java', python: 'Python', javascript: 'JavaScript', go: 'Go' } as const
export const ROLES = {
  sde: { label: 'SDE (general)', hint: 'Software engineer, any team' },
  backend: { label: 'Backend', hint: 'APIs, databases, services' },
  frontend: { label: 'Frontend', hint: 'Web UI, React, performance' },
  fullstack: { label: 'Full-stack', hint: 'Both sides of a web app' },
  data: { label: 'Data / ML', hint: 'Data engineering, analytics, ML' },
} as const
export const COMPANIES = {
  service: { label: 'Service-based', hint: 'TCS, Infosys, Wipro… aptitude + fundamentals' },
  product: { label: 'Product / startups', hint: 'DSA rounds, projects, fundamentals' },
  top_product: { label: 'Top product', hint: 'FAANG-level: harder DSA, early LLD' },
  core: { label: 'Core (ECE / EEE)', hint: 'Electronics, power, embedded: branch subjects + aptitude' },
} as const
export const BRANCHES = { cse: 'CSE', it: 'IT', ece: 'ECE', eee: 'EEE', mech: 'Mechanical', civil: 'Civil', other: 'Other' } as const
/** "What usually gets in the way?" Each answer shows what it changes, so the question never feels like a quiz. */
export const BLOCKERS = {
  irregular_schedule: { label: 'My days are unpredictable', effect: 'A bigger buffer: we plan with less of your time' },
  motivation: { label: 'I lose motivation', effect: 'Shorter sessions (45 min max) and small daily wins' },
  dont_know_what: { label: "I don't know what to study next", effect: 'Every session lists exactly what to cover' },
  stuck_on_problems: { label: 'I get stuck on problems too long', effect: 'Time-boxed practice with a when-to-look-at-the-answer rule' },
  forgetting: { label: 'I forget what I studied', effect: 'Reviews come a little sooner, before you forget' },
  distractions: { label: 'My phone distracts me', effect: 'One clear task per session, nothing open-ended' },
} as const
export const HISTORY = {
  none: { label: 'Not yet', effect: 'We start from the basics of each round' },
  oa_failed: { label: "Didn't clear online tests", effect: 'More timed DSA practice' },
  interview_failed: { label: 'Cleared tests, rejected in interviews', effect: 'More mock interviews and explaining out loud' },
  offers: { label: 'Have offers, want better', effect: 'Deeper topics for stronger companies' },
} as const
export const WORRIES = {
  dsa: 'Coding / DSA', cs: 'CS fundamentals', design: 'System design', aptitude: 'Aptitude', communication: 'Speaking in interviews', projects: 'Projects',
} as const
export const RATING_SUBJECTS = [
  ['dsa', 'DSA'], ['os', 'Operating systems'], ['dbms', 'DBMS'], ['cn', 'Computer networks'], ['oop', 'OOP'],
  ['system_design', 'System design'], ['aptitude', 'Aptitude'],
] as const
export const RATING_LABELS = ['Never studied', 'Basics', 'Okay', 'Good', 'Strong']

export const STUDY_TIMES = {
  morning: { label: 'Morning', hint: 'Before 12' }, afternoon: { label: 'Afternoon', hint: '12 to 5' },
  evening: { label: 'Evening', hint: '5 to 9' }, night: { label: 'Late night', hint: 'After 9' },
} as const
/** Coding sites. DSA tasks link to a problem list on the ones you pick (LeetCode and Codeforces by topic). */
export const PLATFORMS = {
  leetcode: 'LeetCode', gfg: 'GeeksforGeeks', codeforces: 'Codeforces', codechef: 'CodeChef', hackerrank: 'HackerRank',
  code360: 'Code360 (Coding Ninjas)',
} as const
export const PROBLEM_LEVELS = {
  easy: 'Mostly easy', easy_medium: 'Easy and medium', medium: 'Mostly medium', medium_hard: 'Medium and hard',
} as const
export const DSA_AREAS = {
  arrays: 'Arrays and strings', search_sort: 'Sorting and binary search', lists_stacks: 'Linked lists, stacks, queues',
  recursion: 'Recursion and backtracking', trees: 'Trees and heaps', graphs: 'Graphs', greedy: 'Greedy and intervals',
  dp: 'Dynamic programming', math: 'Maths and bits',
} as const
export const PROJECT_WORRIES = {
  idea: { label: "I don't know what to build", effect: 'More time to pick a real problem and scope it' },
  finishing: { label: 'I start projects but never finish', effect: 'One small project, finished and deployed first' },
  original: { label: 'Mine look like tutorial copies', effect: 'A feature of your own and a real user problem' },
  explaining: { label: 'Explaining it in interviews', effect: 'More time on your project story and its trade-offs' },
  deploying: { label: 'Deploying and hosting it', effect: 'More time to deploy and write the README' },
  testing: { label: 'Code quality and tests', effect: 'More time on tests and error handling' },
  git: { label: 'Git and GitHub', effect: 'Git workflow becomes a must-do topic' },
  resume: { label: 'Writing it on my resume', effect: 'More time on bullets with real numbers' },
} as const

/** The role from your planner answers as a job title; the backend uses the same words when a role field is blank. */
const ROLE_TITLES = { sde: 'Software Engineer (SDE)', backend: 'Backend Engineer', frontend: 'Frontend Engineer',
  fullstack: 'Full-stack Engineer', data: 'Data / ML Engineer' } as const
export function roleTitle(p?: { target_role?: keyof typeof ROLE_TITLES | null; status?: string; goal?: string | null } | null) {
  if (!p?.target_role) return null
  return ROLE_TITLES[p.target_role] + (p.status === 'student' && p.goal === 'internship' ? ' intern' : '')
}
