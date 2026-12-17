# Starleaf offline catalog

The adapted data file `sky.csv.gz` is licensed under [Creative Commons Attribution-ShareAlike 4.0 International](https://creativecommons.org/licenses/by-sa/4.0/). Credit both projects when redistributing the data and share adaptations under the same terms. This notice applies to the catalog data. Neither project endorses Starleaf.

- [HYG Database v4.1](https://github.com/astronexus/HYG-Database/tree/main/hyg), David Nash / Astronomy Nexus, CC BY-SA 4.0. The [HYG input](https://raw.githubusercontent.com/astronexus/HYG-Database/main/hyg/CURRENT/hygdata_v41.csv) contributes 41,394 stars with HIP identifiers and apparent magnitude at most 8.
- [OpenNGC](https://github.com/mattiaverga/OpenNGC), Mattia Verga and contributors, CC BY-SA 4.0. The [main table](https://raw.githubusercontent.com/mattiaverga/OpenNGC/master/database_files/NGC.csv) and [addendum](https://raw.githubusercontent.com/mattiaverga/OpenNGC/master/database_files/addendum.csv) contribute 12,159 objects after excluding duplicates, non-existent objects, single and double stars, novae, unclassified entries and missing positions.

Starleaf selects columns, converts coordinates to decimal degrees rounded to six places, substitutes Messier identifiers when available, uses the NGC 2244 alias for NGC 2239, sorts and compresses the combined records. Each row stores J2000 right ascension, declination, object type, identifier and magnitude when available. No proper motion or parallax correction is applied. Chinese labels are maintained separately.

For a rebuild, save the three linked CSV files under their original names in a local directory. Run `python3 examples/build_catalog.py /path/to/directory` from the project root. The script checks input SHA-256 values against the snapshot before writing the catalog. Review any upstream changes before updating the hashes. Normal use requires no download or connection.
