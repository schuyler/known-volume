import pandas as pd
from astroquery.vizier import Vizier
from astroquery.gaia import Gaia

v = Vizier(row_limit=-1, columns=['**'])
v.VIZIER_SERVER = 'vizier.cfa.harvard.edu'
rey = v.get_catalogs('J/A+A/650/A201')[0].to_pandas()
rey.to_parquet('db/reyle2021_10pc.parquet', index=False, compression='zstd')
print(f"Wrote db/reyle2021_10pc.parquet ({len(rey)} rows)\n")

print("ObjType:\n", rey.ObjType.value_counts(dropna=False).to_string(), "\n")
print("Parallax source (r_plx):\n", rey.r_plx.value_counts(dropna=False).to_string(), "\n")

gaia = pd.read_parquet('db/gaia_within_10pc.parquet')
gid = set(gaia.source_id)
has_id = rey.GaiaEDR3.notna()
rey['in_query'] = rey.GaiaEDR3.isin(gid)

print("Census objects:", len(rey))
print("  matched in our Gaia file:", rey.in_query.sum())
print("  have Gaia ID, not in our file:", (has_id & ~rey.in_query).sum())
print("  no Gaia ID:", (~has_id).sum(), "\n")

print("No Gaia ID, by ObjType:\n", rey[~has_id].ObjType.value_counts().to_string(), "\n")
print("No Gaia ID, sample:\n",
      rey[~has_id][['Name', 'ObjType', 'SpType', 'plx', 'r_plx', 'Gmag', 'Vmag']].head(40).to_string(), "\n")

dropped = rey[has_id & ~rey.in_query]
ids = ",".join(str(int(x)) for x in dropped.GaiaEDR3)
if ids:
    q = (f"SELECT source_id, parallax, parallax_error, astrometric_params_solved, phot_g_mean_mag, ruwe "
         f"FROM gaiadr3.gaia_source WHERE source_id IN ({ids})")
    dr3 = Gaia.launch_job(q).get_results().to_pandas()
    m = dropped.merge(dr3, left_on='GaiaEDR3', right_on='source_id', how='left')
    print("Have Gaia ID but dropped by query:\n",
          m[['Name', 'ObjType', 'SpType', 'plx', 'r_plx', 'parallax', 'parallax_error',
             'astrometric_params_solved', 'phot_g_mean_mag', 'ruwe']].to_string(), "\n")

extra = gaia[~gaia.source_id.isin(set(rey.GaiaEDR3.dropna()))]
print(f"In our Gaia file but not in census: {len(extra)}")
print(extra[['source_id', 'parallax', 'parallax_over_error', 'phot_g_mean_mag', 'bp_rp', 'ruwe']]
      .sort_values('parallax', ascending=False).to_string())
