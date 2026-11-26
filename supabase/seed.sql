insert into public.categories (name, kind, icon)
select v.name, v.kind, v.icon
from (values
  ('Salary', 'income', 'wallet'),
  ('Business', 'income', 'briefcase'),
  ('Freelance', 'income', 'laptop'),
  ('Gifts', 'income', 'gift'),
  ('Other income', 'income', 'plus-circle'),
  ('Food', 'expense', 'utensils'),
  ('Transportation', 'expense', 'bus'),
  ('Rent', 'expense', 'home'),
  ('Education', 'expense', 'book'),
  ('Internet & Airtime', 'expense', 'wifi'),
  ('Health', 'expense', 'heart'),
  ('Shopping', 'expense', 'shopping-bag'),
  ('Entertainment', 'expense', 'film'),
  ('Utilities', 'expense', 'zap'),
  ('Other expenses', 'expense', 'more')
) as v(name, kind, icon)
where not exists (
  select 1 from public.categories c
  where c.name = v.name and c.user_id is null
);