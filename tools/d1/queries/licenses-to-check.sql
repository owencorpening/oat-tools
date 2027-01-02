/* Assets whose saved license came from the mistakes in #207. Only reads.
   How to run it: tools/d1/README.md, "Licenses to check". */
WITH link AS (
  SELECT id,
    replace(replace(replace(
      CASE WHEN instr(source_url, '://') > 0 THEN substr(source_url, instr(source_url, '://') + 3) ELSE source_url END,
    '?', '/'), '#', '/'), '\', '/') || '/' AS rest
  FROM asset
), authority AS (
  SELECT id, substr(rest, 1, instr(rest, '/') - 1) AS name FROM link
), named AS (
  SELECT id, substr(name, instr(name, '@') + 1) || ':' AS name FROM authority
), site AS (
  /* The dot in front lets one pattern match a site and its subdomains. */
  SELECT id, '.' || lower(substr(name, 1, instr(name, ':') - 1)) AS host FROM named
), stock AS (
  SELECT id, host,
    host LIKE '%.unsplash.com' OR host LIKE '%.pexels.com' OR host LIKE '%.pixabay.com' AS is_stock
  FROM site
), checked AS (
  SELECT a.id, a.status, a.display_name, a.license, a.source_url, a.created_at,
    CASE
      WHEN a.license = 'CC0 Equivalent (No Attribution)' AND NOT coalesce(s.is_stock, 0)
        THEN 'free license, but not from a stock site'
      WHEN upper(trim(a.license)) IN ('MANUAL CHECK REQUIRED', 'UNKNOWN')
        AND (a.provider IS NOT NULL OR s.is_stock OR s.host LIKE '%.wikimedia.org'
          OR s.host LIKE '%.openverse.org' OR s.host LIKE '%.loc.gov')
        THEN 'no license saved, but the source may state one'
    END AS reason
  FROM asset a JOIN stock s ON s.id = a.id
  WHERE a.status <> 'discarded'
)
SELECT reason, id, status, display_name, license, source_url, created_at
FROM checked
WHERE reason IS NOT NULL
ORDER BY reason, created_at
