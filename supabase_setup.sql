-- PAKK community listings: run this ONCE in Supabase (SQL Editor -> New query -> paste -> Run).

create table if not exists public.user_listings (
  id            uuid primary key default gen_random_uuid(),
  created_at    timestamptz not null default now(),
  approved      boolean not null default false,          -- you flip this to true to publish a listing
  address       text not null check (char_length(address) between 5 and 200),
  lat           double precision not null check (lat between -90 and 90),
  lng           double precision not null check (lng between -180 and 180),
  rent          integer not null check (rent between 300 and 20000),
  beds          smallint not null check (beds between 0 and 10),
  baths         numeric(3,1) not null check (baths between 0 and 10),
  sqft          integer check (sqft is null or sqft between 50 and 20000),
  property_type text check (property_type is null or char_length(property_type) <= 40),
  vibes         text[] not null check (
                  cardinality(vibes) between 1 and 3
                  and vibes <@ array['Walkable & lively','Quiet & residential','Nightlife & dining','Green & outdoorsy','Family-friendly']::text[]
                ),
  description   text check (description is null or char_length(description) <= 400),
  contact       text check (contact is null or char_length(contact) <= 120)  -- shown publicly once approved
);

alter table public.user_listings enable row level security;

-- Visitors can read ONLY approved listings.
create policy "anyone can read approved listings"
  on public.user_listings for select to anon
  using (approved = true);

-- Visitors can submit new listings, but only as unapproved. They cannot edit or delete anything.
create policy "anyone can submit unapproved listings"
  on public.user_listings for insert to anon
  with check (approved = false);

grant select, insert on public.user_listings to anon;
