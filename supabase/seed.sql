insert into public.categories(name,kind,icon) values
('Salary','income','wallet'),('Business','income','briefcase'),
('Freelance','income','laptop'),('Gifts','income','gift'),
('Other income','income','plus-circle'),('Food','expense','utensils'),
('Transportation','expense','bus'),('Rent','expense','home'),
('Education','expense','book'),('Internet & Airtime','expense','wifi'),
('Health','expense','heart'),('Shopping','expense','shopping-bag'),
('Entertainment','expense','film'),('Utilities','expense','zap'),
('Other expenses','expense','more')
on conflict(name) do update set kind=excluded.kind,icon=excluded.icon;
