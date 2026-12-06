-- Repair only missing-name sentinels, without disabling forced RLS.
SELECT set_config('app.system', 'on', true);
UPDATE contacts SET name=''
WHERE lower(trim(name)) IN ('none','null','undefined','sem nome');
SELECT set_config('app.system', '', true);
