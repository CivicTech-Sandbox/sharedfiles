import csv

import pandas as pd
from tkinter import filedialog, Tk
import geopandas as gpd
import matplotlib.pyplot as plt
import contextily as ctx
from shapely import wkt
from shapely.errors import GEOSException
import os

class HeatMapGenerator:
    def __init__(self):
        self.df = self.select_excel(sheet_name='Sheet1')

        self.df_out = self.add_multipolygon_from_file(self.df)
        self.df_out = self.format_multipolygon_column(self.df_out)
        print(self.df_out)
        self.plot_index_heatmap(self.df_out)

    def format_multipolygon_column(self,df):
        """
        Transform the 'MULTIPOLYGON' column of a DataFrame from GeoJSON dictionaries to WKT strings.

        The function modifies the DataFrame in place and also returns it.

        Parameters:
            df (pd.DataFrame): Input DataFrame that must contain a column named 'MULTIPOLYGON'.

        Returns:
            pd.DataFrame: The same DataFrame with the column converted.

        Raises:
            ValueError: If the required column is missing.
        """
        if 'MULTIPOLYGON' not in df.columns:
            raise ValueError("DataFrame must have a column named 'MULTIPOLYGON'.")

        def convert_cell(val):
            if pd.isna(val):
                return val
            # If it's a dictionary, try to convert; otherwise leave unchanged
            if isinstance(val, dict):
                return self.geojson_multipolygon_to_wkt(val)
            return val

        df['MULTIPOLYGON'] = df['MULTIPOLYGON'].apply(convert_cell)
        return df

    def geojson_multipolygon_to_wkt(self,multipolygon_dict):
        """
        Convert a GeoJSON MultiPolygon dictionary to a WKT string.

        Parameters:
            multipolygon_dict (dict or any): A dictionary containing 'type' and 'coordinates' keys.
                Expected structure: {
                    "type": "MultiPolygon",
                    "coordinates": [
                        [  # polygon 0
                            [ [lon, lat], [lon, lat], ... ],  # outer ring
                            [ [lon, lat], [lon, lat], ... ],  # optional hole
                            ...
                        ],
                        [  # polygon 1 (if any)
                            ...
                        ]
                    ]
                }

        Returns:
            str or original value: WKT string like "MULTIPOLYGON (((x1 y1, x2 y2, ...)))"
            If the input is not a dictionary or lacks 'coordinates', it is returned unchanged.
        """
        # If it's not a dictionary or missing coordinates, return as is (e.g., NaN, already string)
        if not isinstance(multipolygon_dict, dict) or 'coordinates' not in multipolygon_dict:
            return multipolygon_dict

        coords = multipolygon_dict['coordinates']
        # coords is a list of polygons; each polygon is a list of rings (first outer, then holes)

        polygons = []
        for polygon in coords:
            rings = []
            for ring in polygon:
                # Convert each point [lon, lat] to "lon lat"
                points_str = ", ".join(f"{p[0]} {p[1]}" for p in ring)
                rings.append(f"({points_str})")
            # Join rings with commas and enclose in parentheses
            polygons.append("(" + ", ".join(rings) + ")")

        # Join all polygons and add the MULTIPOLYGON prefix
        wkt = "MULTIPOLYGON (" + ", ".join(polygons) + ")"
        return wkt

    def add_multipolygon_from_file(self, dataframe_b):
        """
            Loads 'communinput.json' from the script's directory into a DataFrame (dataframe_a),
            then adds a column 'MULTIPOLYGON' to dataframe_b and populates it with the
            corresponding 'multipolygon' values from dataframe_a where the 'name' columns match,
            ignoring case differences.

            Parameters:
            dataframe_b (pd.DataFrame): Input DataFrame that must contain a 'name' column.

            Returns:
            pd.DataFrame: The modified dataframe_b with the new 'MULTIPOLYGON' column.

            Raises:
            FileNotFoundError: If 'communinput.json' is not found in the script's directory.
            KeyError: If required columns ('name' in either DataFrame or 'multipolygon' in dataframe_a) are missing.
            """
        # Get the directory of the current script
        script_dir = os.path.dirname(os.path.abspath(__file__))
        file_path = os.path.join(script_dir, 'communinput.json')

        # Load dataframe_a from JSON
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"The file 'communinput.json' was not found at {file_path}")

        dataframe_a = pd.read_json(file_path)

        # Check required columns in dataframe_a
        if 'name' not in dataframe_a.columns:
            raise KeyError("dataframe_a must contain a 'name' column.")
        if 'multipolygon' not in dataframe_a.columns:
            raise KeyError("dataframe_a must contain a 'multipolygon' column.")

        # Check that dataframe_b has a 'name' column
        if 'name' not in dataframe_b.columns:
            raise KeyError("dataframe_b must contain a 'name' column.")

        # Build a lookup dictionary from dataframe_a:
        # Keys are lowercased (and stripped) community names, values are multipolygon geometries.
        # If duplicate names exist in dataframe_a (case-insensitive), the last occurrence wins.
        name_to_multipoly = {}
        for _, row in dataframe_a.iterrows():
            # Normalize the name: strip whitespace and convert to lower case
            key = str(row['name']).strip().lower()
            name_to_multipoly[key] = row['multipolygon']

        # Add the MULTIPOLYGON column to dataframe_b using a case-insensitive lookup
        # We normalize the names in dataframe_b the same way before mapping.
        dataframe_b['MULTIPOLYGON'] = dataframe_b['name'].apply(
            lambda x: name_to_multipoly.get(str(x).strip().lower())
        )

        return dataframe_b

    def plot_index_heatmap(self,df, multipolygon_col='MULTIPOLYGON', index_col='Index',
                           cmap='RdYlGn_r', figsize=(12, 10),
                           basemap_source=ctx.providers.OpenStreetMap.Mapnik):
        """
        Plot MULTIPOLYGONs from a DataFrame on a map, coloured by an index value.

        Parameters
        ----------
        df : pandas.DataFrame
            DataFrame containing at least two columns:
            - multipolygon_col: WKT strings of MULTIPOLYGON geometries
            - index_col      : numeric values (preferably 0–100)
        multipolygon_col : str, default='MULTIPOLYGON'
            Name of the column with WKT geometries.
        index_col : str, default='Index'
            Name of the column with index values.
        cmap : str or matplotlib colormap, default='RdYlGn_r'
            Colormap for the fill. 'RdYlGn_r' gives green → red (low→high).
        figsize : tuple, default=(12,10)
            Size of the figure.
        basemap_source : contextily.tile._TileProvider, optional
            Tile provider for the basemap (e.g., ctx.providers.CartoDB.Positron).
        """
        # --- Validate columns ---
        if multipolygon_col not in df.columns or index_col not in df.columns:
            raise ValueError(f"Columns '{multipolygon_col}' and/or '{index_col}' not found.")

        # --- Convert WKT to geometries, skipping invalid ones ---
        geometries = []
        valid_indices = []
        for idx, wkt_str in enumerate(df[multipolygon_col]):
            try:
                # Skip empty or non-string values
                if pd.isna(wkt_str) or not isinstance(wkt_str, str) or wkt_str.strip() == '':
                    print(f"Warning: Row {idx} has empty/invalid WKT – skipping.")
                    continue
                geom = wkt.loads(wkt_str)
                geometries.append(geom)
                valid_indices.append(idx)
            except GEOSException as e:
                print(f"Warning: Row {idx} could not be parsed – skipping. Error: {e}")
                continue

        if len(geometries) == 0:
            raise ValueError("No valid geometries found in the MULTIPOLYGON column.")

        # Create GeoDataFrame with only valid rows
        gdf = gpd.GeoDataFrame(
            df.iloc[valid_indices][[index_col]].reset_index(drop=True),
            geometry=geometries,
            crs='EPSG:4326'
        )

        # --- Convert to Web Mercator for basemap ---
        gdf_web = gdf.to_crs(epsg=3857)

        # --- Plot ---
        fig, ax = plt.subplots(figsize=figsize)

        gdf_web.plot(column=index_col, ax=ax, cmap=cmap,
                     edgecolor='black', linewidth=0.5,
                     legend=True,
                     legend_kwds={'label': f'{index_col} (0–100)', 'orientation': 'vertical'})

        ctx.add_basemap(ax, source=basemap_source)

        # Adjust limits
        bounds = gdf_web.total_bounds
        margin = 0.05
        x_margin = (bounds[2] - bounds[0]) * margin
        y_margin = (bounds[3] - bounds[1]) * margin
        ax.set_xlim(bounds[0] - x_margin, bounds[2] + x_margin)
        ax.set_ylim(bounds[1] - y_margin, bounds[3] + y_margin)

        ax.set_axis_off()
        plt.title(f'{index_col} Heatmap')
        plt.tight_layout()
        plt.show()

    import pandas as pd
    from tkinter import Tk, filedialog


    def select_excel(self, sheet_name=0, **kwargs):
        """
        Open a file dialog to select an Excel spreadsheet and load its worksheet data
        into a pandas DataFrame.

        Parameters
        ----------
        sheet_name : str, int, list, or None, default 0
            Strings are used for sheet names, integers for sheet indices (0-based).
            Lists of strings/ints are used to request multiple sheets.
            If None, all sheets are returned as a dictionary of DataFrames.
        **kwargs : additional keyword arguments
            Passed directly to pandas.read_excel() (e.g., skiprows, usecols, dtype).

        Returns
        -------
        pandas.DataFrame or dict of DataFrames
            If sheet_name is a single sheet (string or int), returns a DataFrame.
            If sheet_name is a list or None, returns a dictionary of DataFrames.
            Returns None if no file is selected.

        Example
        -------

        """
        # Initialize tkinter and hide the root window
        root = Tk()
        root.withdraw()
        root.attributes('-topmost', True)  # bring dialog to front

        # Open file dialog
        file_path = filedialog.askopenfilename(
            title="Select Excel file",
            filetypes=[("Excel files", "*.xlsx *.xls"), ("All files", "*.*")]
        )

        # Destroy the tkinter window
        root.destroy()

        if not file_path:
            print("No file selected.")
            return None

        try:
            # Read the Excel file
            data = pd.read_excel(file_path, sheet_name=sheet_name, dtype={'MULTIPOLYGON': str},**kwargs)

            return data
        except Exception as e:
            print(f"Error reading Excel file: {e}")
            return None


test = HeatMapGenerator()