import type { Principal, Role } from '@/api/common'

// Public demo credentials from contract section 16.1. They only exist in the synthetic demo world.
export const DEMO_PASSWORD = 'opsdesk-demo'

type DemoUser = { id: string; email: string; name: string; role: Role; note: string; agency?: string; supplier?: string; region?: string }

export const DEMO_USERS: DemoUser[] = [
  { id: 'usr_priya_mns', email: 'priya@monsoontrails.example', name: 'Priya', role: 'agency_user', note: 'Monsoon Trails, Mumbai', agency: 'agy_mns' },
  { id: 'usr_arjun_bnr', email: 'arjun@banyanroute.example', name: 'Arjun', role: 'agency_user', note: 'Banyan Route Travels, Bengaluru', agency: 'agy_bnr' },
  { id: 'usr_layla_flc', email: 'layla@falconcrest.example', name: 'Layla', role: 'agency_user', note: 'Falcon Crest Tours, Dubai', agency: 'agy_flc' },
  { id: 'usr_wei_mrl', email: 'wei@merlionpath.example', name: 'Wei', role: 'agency_user', note: 'Merlion Path Holidays, Singapore', agency: 'agy_mrl' },
  { id: 'usr_anita', email: 'anita@tbo-ops.example', name: 'Anita', role: 'ops_agent', note: 'Agent, Middle East', region: 'middle_east' },
  { id: 'usr_omar', email: 'omar@tbo-ops.example', name: 'Omar', role: 'ops_agent', note: 'Agent, Middle East', region: 'middle_east' },
  { id: 'usr_rahul', email: 'rahul@tbo-ops.example', name: 'Rahul', role: 'ops_agent', note: 'Agent, India', region: 'india' },
  { id: 'usr_mei', email: 'mei@tbo-ops.example', name: 'Mei', role: 'ops_agent', note: 'Agent, Southeast Asia', region: 'southeast_asia' },
  { id: 'usr_kiran', email: 'kiran@tbo-ops.example', name: 'Kiran', role: 'ops_agent', note: 'Agent, finance desk' },
  { id: 'usr_esha', email: 'esha@tbo-ops.example', name: 'Esha', role: 'escalation_manager', note: 'Escalation manager' },
  { id: 'usr_vikram', email: 'vikram@tbo-ops.example', name: 'Vikram', role: 'ops_lead', note: 'Operations lead' },
  { id: 'usr_admin', email: 'admin@tbo-ops.example', name: 'Admin', role: 'admin', note: 'Administrator' },
  { id: 'usr_sup_azure', email: 'reservations@azurecreek.example', name: 'Azure Creek', role: 'supplier', note: 'Hotel, Dubai', supplier: 'sup_azure_creek' },
  { id: 'usr_sup_lotus', email: 'reservations@lotusbay.example', name: 'Lotus Bay', role: 'supplier', note: 'Resort, Phuket', supplier: 'sup_lotus_bay' },
]

export const toPrincipal = (user: DemoUser): Principal => ({
  user_id: user.id,
  role: user.role,
  agency_id: user.agency ?? null,
  supplier_id: user.supplier ?? null,
  region: user.region ?? null,
  display_name: user.name,
  acting_as: 'human',
})
