# Amsterdam Facility Placement Model

import geopandas as gpd

from pathlib import Path

import pyogrio

import shapely.geometry as geom
import geopandas as gpd
from shapely.geometry import shape

import numpy as np

import requests
import pandas as pd

import pyarrow

from collections import Counter

import matplotlib.pyplot as plt


# BAG DATA:
# https://data.overheid.nl/en/dataset/10491-bag#panel-resources
# https://api.data.amsterdam.nl/v1/wfs/bag/



def fetch_all_cbs_grid(year=2018, bbox=(4.72, 52.28, 5.05, 52.43), limit=1000):
    base = "https://api.pdok.nl/cbs/vierkantstatistieken100m/ogc/v1/collections/vierkant100/items"
    params = {
        "f": "json",
        "jaarcode": str(year),
        "bbox": ",".join(map(str, bbox)),
        "bbox-crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84",
        "crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84",
        "limit": str(limit),
    }

    feats = []
    url = base
    while True:
        r = requests.get(url, params=params, timeout=60)
        r.raise_for_status()
        data = r.json()

        feats.extend(data.get("features", []))

        # find next page
        next_url = None
        for link in data.get("links", []):
            if link.get("rel") == "next" and link.get("href"):
                next_url = link["href"]
                break

        if not next_url:
            break

        # after first request, params are encoded in next_url already
        url = next_url
        params = None

    gdf = gpd.GeoDataFrame.from_features(feats, crs="EPSG:4326")
    return gdf




def load_data(bag_file, grid_file):
    bag = gpd.read_file(bag_file)
    grid = gpd.read_file(grid_file)
    # Ensure same projection (use Dutch RD New for accurate distances)
    bag = bag.to_crs("EPSG:28992")
    grid = grid.to_crs("EPSG:28992")
    return bag, grid

def new_buildings_for_year(bag, year):
    # Only buildings constructed in a given year
    buildings = bag[bag["bouwjaar"] == year].copy()
    # Use centroids for distance calculations
    buildings["geometry"] = buildings.centroid
    return buildings

def compute_nearest_distance(grid, facilities):
    def nearest_distance(point):
        return facilities.geometry.distance(point).min()
    grid["dist"] = grid.geometry.apply(nearest_distance)
    return grid

def social_welfare(grid, weight_col=None):
    if weight_col and weight_col in grid.columns:
        return (grid["dist"] * grid[weight_col]).sum()
    else:
        return grid["dist"].sum()


### Loading Data

# Loading CBS Data


# Loading Wijk data




# Loading BAG data
# Load building data

# Load building function data e.g. school, healthcare, etc.



### Data manipulation

# Reformatting School dat
school_cols = [
    "dichtstbijzijnde_basisonderwijs_afstand_in_km",
    "dichtstbijzijnde_voortgezet_onderwijs_afstand_in_km",
    "dichtstbijzijnde_buitenschoolse_opvang_afstand_in_km",
]

gdf["d_school"] = gdf[school_cols].min(axis=1)

gdf[["d_school", "dichtstbijzijnde_huisartsenpost_afstand_in_km"]].describe()


sentinel = -99997

cols = [
    "d_school",
    "dichtstbijzijnde_huisartsenpost_afstand_in_km",
]


health_cols = [
    "dichtstbijzijnde_apotheek_afstand_in_km",
    "dichtstbijzijnde_huisartsenpost_afstand_in_km",
]

gdf["d_health"] = gdf[health_cols].replace(-99997, np.nan).min(axis=1)

gdf[["d_health", "d_school"]].describe()

len(gdf)

gdf[cols] = gdf[cols].replace(sentinel, np.nan)

gdf[cols].describe()

# Attaching function to building


# 



### Neighborhood Identification
# Each grid cell is assigned a corresponding wijk




### Find Candidate Sites using BAG data

# For testing
def pick_random_cell(gdf, pop_col="aantal_inwoners", min_pop=1, seed=None):
    """
    Returns a random grid cell with at least `min_pop` inhabitants.
    """
    if seed is not None:
        np.random.seed(seed)

    eligible = gdf[gdf[pop_col] >= min_pop]
    return eligible.sample(1).iloc[0]

def pick_most_populated_cell(gdf, pop_col="aantal_inwoners"):
    """
    Returns the row (as a Series) corresponding to the grid cell
    with the highest population.
    """
    idx = gdf[pop_col].idxmax()
    return gdf.loc[idx]


site_cell = pick_random_cell(gdf, seed=42)
site_geom = site_cell.geometry


gdf["d_site_km"] = gdf.geometry.distance(site_geom) / 1000 # divide by 1000 to convert to km

gdf["U_health"] = (gdf["d_health"] - gdf["d_site_km"]).clip(lower=0)
gdf["U_school"] = (gdf["d_school"] - gdf["d_site_km"]).clip(lower=0)



# BAG data is 
# This finds all buildings built in the following year

# Collect Buildings from a Year

# Join to VBO data to get functions

# Filter to buildings with functions in alternative set
# buildings are limited to those that are used for {health, school}



### Analysis functions


### Choose Sites
def choose_k_sites(gdf, k, pop_col="aantal_inwoners", seed=0):
    rng = np.random.default_rng(seed)
    eligible = gdf[gdf[pop_col] > 0]
    idx = rng.choice(eligible.index.to_numpy(), size=min(k, len(eligible)), replace=False)
    return list(idx)


### Define Electorate
def electorate_proximity(gdf, r_km):
    return gdf["d_site_km"] <= r_km

def electorate_wijk(gdf, site_idx, wijk_col="wijkcode"):
    wk = gdf.loc[site_idx, wijk_col]
    if pd.isna(wk):
        # fallback: if site has no wijk, electorate is just that cell
        return gdf.index == site_idx
    return gdf[wijk_col] == wk


### Calculate Utilties
def compute_utilities(gdf, site_geom):
    d_site_km = gdf.geometry.distance(site_geom) / 1000.0
    U_health = np.maximum(0.0, gdf["d_health"].to_numpy() - d_site_km.to_numpy())
    U_school = np.maximum(0.0, gdf["d_school"].to_numpy() - d_site_km.to_numpy())
    return d_site_km, U_health, U_school



def utilities_raw_and_fractional(gdf, site_geom):
    # distance from each cell geometry to site (km)
    d_site_km = (gdf.geometry.distance(site_geom) / 1000.0).to_numpy()

    dH = gdf["d_health"].to_numpy(dtype=float)
    dS = gdf["d_school"].to_numpy(dtype=float)

    # raw gains in km
    U_H_raw = np.maximum(0.0, dH - d_site_km)
    U_S_raw = np.maximum(0.0, dS - d_site_km)

    # fractional improvements, bounded in [0,1]
    U_H_frac = np.zeros_like(dH, dtype=float)
    U_S_frac = np.zeros_like(dS, dtype=float)

    # special care is given to avoid dividing by zero errors
    np.divide((dH - d_site_km), dH, out=U_H_frac, where=(dH > 0))
    np.divide((dS - d_site_km), dS, out=U_S_frac, where=(dS > 0))

    U_H_frac = np.maximum(0.0, U_H_frac)
    U_S_frac = np.maximum(0.0, U_S_frac)


    return d_site_km, U_H_raw, U_S_raw, U_H_frac, U_S_frac

def precompute_type_expectations(gdf):
    dH = gdf["d_health"].to_numpy(dtype=float)
    dS = gdf["d_school"].to_numpy(dtype=float)
    return float(np.mean(dH)), float(np.mean(dS))

def utilities_raw_fractional_and_expnorm(gdf, site_geom, EH, ES, eps=1e-9):
    # distance from each cell geometry to site (km)
    d_site_km = (gdf.geometry.distance(site_geom) / 1000.0).to_numpy()

    dH = gdf["d_health"].to_numpy(dtype=float)
    dS = gdf["d_school"].to_numpy(dtype=float)

    # raw gains in km
    U_H_raw = np.maximum(0.0, dH - d_site_km)
    U_S_raw = np.maximum(0.0, dS - d_site_km)

    # fractional improvements, bounded in [0,1]
    U_H_frac = np.zeros_like(dH, dtype=float)
    U_S_frac = np.zeros_like(dS, dtype=float)
    np.divide((dH - d_site_km), dH, out=U_H_frac, where=(dH > 0))
    np.divide((dS - d_site_km), dS, out=U_S_frac, where=(dS > 0))
    U_H_frac = np.maximum(0.0, U_H_frac)
    U_S_frac = np.maximum(0.0, U_S_frac)

    # expectation-normalized raw gains (unitless, ballot-level)
    U_H_norm = U_H_raw / (EH + eps)
    U_S_norm = U_S_raw / (ES + eps)

    return d_site_km, U_H_raw, U_S_raw, U_H_frac, U_S_frac, U_H_norm, U_S_norm

### Running a Single Election

# Election with one utility metric (non-normalized)
def run_site_election(gdf, site_geom, r_km, pop_col="aantal_inwoners"):
    d_site_km = gdf.geometry.distance(site_geom) / 1000.0
    mask = d_site_km <= r_km

    # utilities for this site (gain if built here)
    U_health = (gdf["d_health"] - d_site_km).clip(lower=0)
    U_school = (gdf["d_school"] - d_site_km).clip(lower=0)

    sub = gdf.loc[mask]
    w = sub[pop_col].to_numpy()

    vote_health = w[(U_health.loc[mask] > U_school.loc[mask]).to_numpy()].sum()
    vote_school = w[(U_school.loc[mask] > U_health.loc[mask]).to_numpy()].sum()

    winner = "health" if vote_health > vote_school else ("school" if vote_school > vote_health else "tie")
    return winner

# Running multiple utility metrics
def weighted_majority_two_alts_from_arrays(gdf, mask, U_health, U_school, pop_col="aantal_inwoners"):
    sub = gdf.loc[mask]
    w = sub[pop_col].to_numpy(dtype=float)

    # align utility arrays to sub rows using boolean mask
    uh = U_health[mask.to_numpy()]
    us = U_school[mask.to_numpy()]

    vote_h = w[(uh > us)].sum()
    vote_s = w[(us > uh)].sum()

    if vote_h > vote_s:
        return "health", vote_h, vote_s, w.sum()
    elif vote_s > vote_h:
        return "school", vote_h, vote_s, w.sum()
    else:
        return "tie", vote_h, vote_s, w.sum()



### Calcualte Fairness Metrics 


def weighted_quantile(values, quantiles, sample_weight):
    """
    Compute weighted quantiles of `values` in [0,1].
    """
    values = np.asarray(values, dtype=float)
    quantiles = np.asarray(quantiles, dtype=float)
    w = np.asarray(sample_weight, dtype=float)

    sorter = np.argsort(values)
    values = values[sorter]
    w = w[sorter]

    cum_w = np.cumsum(w)
    if cum_w[-1] == 0:
        return np.full_like(quantiles, np.nan, dtype=float)

    # normalize to [0,1]
    cum_w = cum_w / cum_w[-1]
    return np.interp(quantiles, cum_w, values)




def end_of_year_metrics(
    gdf,
    built_health_geoms,
    built_school_geoms,
    pop_col="aantal_inwoners",
    bottom_q=0.10,
):
    # baseline distances (km)
    dH = gdf["d_health"].to_numpy(dtype=float)
    dS = gdf["d_school"].to_numpy(dtype=float)

    # updated distances after building (nearest facility logic)
    if built_health_geoms:
        d_to_H = np.vstack([(gdf.geometry.distance(g) / 1000.0).to_numpy()
                            for g in built_health_geoms]).min(axis=0)
        dH_new = np.minimum(dH, d_to_H)
    else:
        dH_new = dH.copy()

    if built_school_geoms:
        d_to_S = np.vstack([(gdf.geometry.distance(g) / 1000.0).to_numpy()
                            for g in built_school_geoms]).min(axis=0)
        dS_new = np.minimum(dS, d_to_S)
    else:
        dS_new = dS.copy()

    # total access improvement (km) across both types
    gain = (dH - dH_new) + (dS - dS_new)

    # population weights
    w = gdf[pop_col].to_numpy(dtype=float)

    # valid cells = entire grid with finite data
    valid = np.isfinite(gain) & np.isfinite(w)
    gain_v = gain[valid]
    w_v = w[valid]

    # weighted mean (utilitarian welfare)
    W = w_v.sum()
    mean_gain = float((w_v * gain_v).sum() / W) if W > 0 else np.nan

    # worst-off cell (Rawlsian floor over cells-as-agents)
    worst_gain = float(np.min(gain_v)) if gain_v.size else np.nan

    # weighted variance (dispersion / inequality)
    if W > 0:
        var_gain = float((w_v * (gain_v - mean_gain) ** 2).sum() / W)
    else:
        var_gain = np.nan

    # 4th metric: bottom-decile mean (population-weighted)
    # (a smoother “egalitarian” statistic than the strict min)
    if W > 0 and gain_v.size:
        q_cut = weighted_quantile(gain_v, [bottom_q], w_v)[0]
        bottom_mask = gain_v <= q_cut
        Wb = w_v[bottom_mask].sum()
        bottom_mean = float((w_v[bottom_mask] * gain_v[bottom_mask]).sum() / Wb) if Wb > 0 else np.nan
    else:
        bottom_mean = np.nan

    return {
        "mean_gain": mean_gain,                  # utilitarian welfare (weighted)
        "worst_gain": worst_gain,                # Rawlsian floor (min over cells)
        "var_gain": var_gain,                    # inequality / dispersion (weighted)
        "bottom_decile_mean": bottom_mean,       # lower-tail welfare (weighted)
        "built_health": len(built_health_geoms),
        "built_school": len(built_school_geoms),
        "n_cells_valid": int(valid.sum()),
    }


### Running a full year of elections

## Proximity based electorate
def simulate_year_proximity(gdf, k=10, r_km=1.0, seed=0):
    site_idxs = choose_k_sites(gdf, k=k, seed=seed)
    built_health, built_school = [], []

    for idx in site_idxs:
        site_geom = gdf.loc[idx].geometry
        winner = run_site_election(gdf, site_geom, r_km=r_km)
        print("winner:", winner)

        if winner == "health":
            built_health.append(site_geom)
        elif winner == "school":
            built_school.append(site_geom)
        # ties: ignore or break ties randomly (your choice)

    metrics = end_of_year_metrics(gdf, built_health, built_school)
    return metrics

def electorate_proximity_for_site(gdf, site_geom, r_km):
    d_site_km = (gdf.geometry.distance(site_geom) / 1000.0)
    return d_site_km <= r_km

# def simulate_year_proximity_given_sites_utilmode(gdf, site_idxs, r_km=1.0, util_mode="raw"):
#     built_health, built_school = [], []

#     for idx in site_idxs:
#         site_geom = gdf.loc[idx].geometry

#         mask = electorate_proximity_for_site(gdf, site_geom, r_km=r_km)

#         d_site_km, U_H_raw, U_S_raw, U_H_frac, U_S_frac = utilities_raw_and_fractional(gdf, site_geom)

#         if util_mode == "raw":
#             winner, *_ = weighted_majority_two_alts_from_arrays(gdf, mask, U_H_raw, U_S_raw)
#         elif util_mode == "frac":
#             winner, *_ = weighted_majority_two_alts_from_arrays(gdf, mask, U_H_frac, U_S_frac)
#         else:
#             raise ValueError("util_mode must be 'raw' or 'frac'")

#         # if winner == "health":
#         #     built_health.append(site_geom)
#         # elif winner == "school":
#         #     built_school.append(site_geom)

#         # Introducing tie logic! Deterministically favor schools (NOT IDEAL)
#         if winner == "health":
#             built_health.append(site_geom)
#         else:  # school or tie
#             built_school.append(site_geom)

#     # evaluate welfare in km (same as before)
#     return end_of_year_metrics(gdf, built_health, built_school)


def simulate_year_proximity_given_sites_utilmode(gdf, site_idxs, r_km=1.0, util_mode="raw"):
    built_health, built_school = [], []

    # expectation baselines computed once per year
    dH = gdf["d_health"].to_numpy(dtype=float)
    dS = gdf["d_school"].to_numpy(dtype=float)
    EH = float(np.mean(dH))
    ES = float(np.mean(dS))

    for idx in site_idxs:
        site_geom = gdf.loc[idx].geometry

        mask = electorate_proximity_for_site(gdf, site_geom, r_km=r_km)

        d_site_km, U_H_raw, U_S_raw, U_H_frac, U_S_frac, U_H_norm, U_S_norm = (
            utilities_raw_fractional_and_expnorm(gdf, site_geom, EH=EH, ES=ES)
        )

        if util_mode == "raw":
            U_H, U_S = U_H_raw, U_S_raw
        elif util_mode == "frac":
            U_H, U_S = U_H_frac, U_S_frac
        elif util_mode == "norm":
            U_H, U_S = U_H_norm, U_S_norm
        else:
            raise ValueError("util_mode must be 'raw', 'frac', or 'norm'")

        winner, *_ = weighted_majority_two_alts_from_arrays(gdf, mask, U_H, U_S)

        # tie-breaking (as you had it): ties go to school
        if winner == "health":
            built_health.append(site_geom)
        else:  # "school" or "tie"
            built_school.append(site_geom)

    # evaluate welfare in km (same as before)
    return end_of_year_metrics(gdf, built_health, built_school)


## Wijk (Neighborhood) Based Electorate
def simulate_year_wijk_given_sites_utilmode(gdf, site_idxs, wijk_col="wijkcode", util_mode="raw"):
    built_health, built_school = [], []

    # expectation baselines computed once per year
    dH = gdf["d_health"].to_numpy(dtype=float)
    dS = gdf["d_school"].to_numpy(dtype=float)
    EH = float(np.mean(dH))
    ES = float(np.mean(dS))

    for idx in site_idxs:
        site_geom = gdf.loc[idx].geometry
        mask = electorate_wijk(gdf, idx, wijk_col=wijk_col)

        d_site_km, U_H_raw, U_S_raw, U_H_frac, U_S_frac, U_H_norm, U_S_norm = (
            utilities_raw_fractional_and_expnorm(gdf, site_geom, EH=EH, ES=ES)
        )
        if util_mode == "raw":
            U_H, U_S = U_H_raw, U_S_raw
        elif util_mode == "frac":
            U_H, U_S = U_H_frac, U_S_frac
        elif util_mode == "norm":
            U_H, U_S = U_H_norm, U_S_norm
        else:
            raise ValueError("util_mode must be 'raw', 'frac', or 'norm'")
        # if winner == "health":
        #     built_health.append(site_geom)
        # elif winner == "school":
        #     built_school.append(site_geom)

        winner, *_ = weighted_majority_two_alts_from_arrays(gdf, mask, U_H, U_S)

        # tie logic: deterministically favor schools (NOT IDEAL)
        if winner == "health":
            built_health.append(site_geom)
        else:  # "school" or "tie"
            built_school.append(site_geom)

    return end_of_year_metrics(gdf, built_health, built_school)

def simulate_year_wijk(gdf, k=10, seed=0, wijk_col="wijkcode"):
    site_idxs = choose_k_sites(gdf, k=k, seed=seed)
    built_health, built_school = [], []

    for idx in site_idxs:
        site_geom = gdf.loc[idx].geometry

        mask = electorate_wijk(gdf, idx, wijk_col=wijk_col)

        # compute utilities for this site (no columns added)
        d_site_km = gdf.geometry.distance(site_geom) / 1000.0
        U_health = (gdf["d_health"] - d_site_km).clip(lower=0)
        U_school = (gdf["d_school"] - d_site_km).clip(lower=0)

        # vote (reuse your two-alt function; pass utilities as temporary series)
        tmp = gdf.copy()
        tmp["U_health"] = U_health
        tmp["U_school"] = U_school

        winner, *_ = weighted_majority_vote_two_alts(tmp, mask)

        print("winner:", winner)

        if winner == "health":
            built_health.append(site_geom)
        elif winner == "school":
            built_school.append(site_geom)

    return end_of_year_metrics(gdf, built_health, built_school)


def simulate_year_proximity_given_sites(gdf, site_idxs, r_km=1.0):
    built_health, built_school = [], []
    for idx in site_idxs:
        site_geom = gdf.loc[idx].geometry
        winner = run_site_election(gdf, site_geom, r_km=r_km)
        # if winner == "health":
        #     built_health.append(site_geom)
        # elif winner == "school":
        #     built_school.append(site_geom)

        # Introducing tie logic! Deterministically favor schools (NOT IDEAL)
        if winner == "health":
            built_health.append(site_geom)
        else:  # school or tie
            built_school.append(site_geom)
    return end_of_year_metrics(gdf, built_health, built_school)

def simulate_year_wijk_given_sites(gdf, site_idxs, wijk_col="wijkcode"):
    built_health, built_school = [], []
    for idx in site_idxs:
        site_geom = gdf.loc[idx].geometry
        mask = electorate_wijk(gdf, idx, wijk_col=wijk_col)

        d_site_km = gdf.geometry.distance(site_geom) / 1000.0
        U_health = (gdf["d_health"] - d_site_km).clip(lower=0)
        U_school = (gdf["d_school"] - d_site_km).clip(lower=0)

        # vote without permanent columns
        tmp = gdf.copy()
        tmp["U_health"] = U_health
        tmp["U_school"] = U_school
        winner, *_ = weighted_majority_vote_two_alts(tmp, mask)

        # if winner == "health":
        #     built_health.append(site_geom)
        # elif winner == "school":
        #     built_school.append(site_geom)

        # Introducing tie logic! Deterministically favor schools (NOT IDEAL)
        if winner == "health":
            built_health.append(site_geom)
        else:  # school or tie
            built_school.append(site_geom)

    return end_of_year_metrics(gdf, built_health, built_school)



def weighted_majority_vote_two_alts(gdf, mask, pop_col="aantal_inwoners",
                                   uA="U_health", uB="U_school",
                                   labelA="health", labelB="school"):
    """
    Two-alternative election. Each voter chooses the alternative with higher utility.
    Votes are weighted by population.
    Ties contribute zero weight (abstain).
    Returns: winner label, vote totals, turnout weight.
    """
    sub = gdf.loc[mask].copy()

    w = sub[pop_col].to_numpy()
    ua = sub[uA].to_numpy()
    ub = sub[uB].to_numpy()

    voteA = (ua > ub) * w
    voteB = (ub > ua) * w

    totalA = voteA.sum()
    totalB = voteB.sum()
    turnout = w.sum()

    if totalA > totalB:
        winner = labelA
    elif totalB > totalA:
        winner = labelB
    else:
        winner = "tie"

    return winner, totalA, totalB, turnout

winner_prox, vH, vS, turnout = weighted_majority_vote_two_alts(gdf, mask_prox)
print("PROX winner:", winner_prox, "| health votes:", vH, "| school votes:", vS, "| turnout pop:", turnout)


# Compute winner


def summarize_alt(gdf, mask, u_col, pop_col="aantal_inwoners"):
    sub = gdf.loc[mask]
    w = sub[pop_col].to_numpy().astype(float)
    u = sub[u_col].to_numpy().astype(float)

    # weighted mean
    mean = (w * u).sum() / w.sum()

    # worst-off (unweighted, across cells) – you can also do weighted-quantile later
    worst = np.nanmin(u)

    # inequality proxy: (unweighted) variance
    var = np.nanvar(u)

    return {"mean_gain": mean, "worst_gain": worst, "var_gain": var, "n_cells": len(sub), "pop": w.sum()}


### Experiment 1: Does changing distance affect Proximity Elections?

# Helper function, winner at a given site and radius 
def election_winner_proximity(gdf, site_idx, r_km, util_mode, EH, ES):
    site_geom = gdf.loc[site_idx].geometry
    mask = electorate_proximity_for_site(gdf, site_geom, r_km=r_km)

    d_site_km, U_H_raw, U_S_raw, U_H_frac, U_S_frac, U_H_norm, U_S_norm = (
        utilities_raw_fractional_and_expnorm(gdf, site_geom, EH=EH, ES=ES)
    )

    if util_mode == "raw":
        U_H, U_S = U_H_raw, U_S_raw
    elif util_mode == "frac":
        U_H, U_S = U_H_frac, U_S_frac
    elif util_mode == "norm":
        U_H, U_S = U_H_norm, U_S_norm
    else:
        raise ValueError("util_mode must be 'raw', 'frac', or 'norm'")

    winner, *_ = weighted_majority_two_alts_from_arrays(gdf, mask, U_H, U_S)
    return winner


def experiment1_proximity_stability(gdf, site_idxs, radii_km, baseline_r_km=1.0, util_mode="raw"):
    radii_km = np.asarray(radii_km, dtype=float)

    # precompute expectations once
    dH = gdf["d_health"].to_numpy(dtype=float)
    dS = gdf["d_school"].to_numpy(dtype=float)
    EH = float(np.mean(dH))
    ES = float(np.mean(dS))

    # baseline winners at r0
    baseline = {
        idx: election_winner_proximity(gdf, idx, r_km=baseline_r_km, util_mode=util_mode, EH=EH, ES=ES)
        for idx in site_idxs
    }

    prev = None

    flip_vs_baseline = []
    flip_vs_prev = []

    share_health, share_school, share_tie = [], [], []

    for r in radii_km:
        winners = []
        flips_b = 0
        flips_p = 0

        for idx in site_idxs:
            w = election_winner_proximity(gdf, idx, r_km=float(r), util_mode=util_mode, EH=EH, ES=ES)
            winners.append(w)

            if w != baseline[idx]:
                flips_b += 1
            if prev is not None and w != prev[idx]:
                flips_p += 1

        flip_vs_baseline.append(flips_b / len(site_idxs))
        flip_vs_prev.append(np.nan if prev is None else flips_p / len(site_idxs))

        c = Counter(winners)
        share_health.append(c.get("health", 0) / len(site_idxs))
        share_school.append(c.get("school", 0) / len(site_idxs))
        share_tie.append(c.get("tie", 0) / len(site_idxs))

        prev = {idx: w for idx, w in zip(site_idxs, winners)}

    return {
        "radii_km": radii_km,
        "flip_vs_baseline": np.array(flip_vs_baseline, dtype=float),
        "flip_vs_prev": np.array(flip_vs_prev, dtype=float),
        "share_health": np.array(share_health, dtype=float),
        "share_school": np.array(share_school, dtype=float),
        "share_tie": np.array(share_tie, dtype=float),
        "baseline_r_km": float(baseline_r_km),
        "util_mode": util_mode,
        "EH": EH,
        "ES": ES,
    }


def plot_experiment1_flip_rates(res, n_sites):
    r = res["radii_km"]
    y_base = res["flip_vs_baseline"]
    y_prev = res["flip_vs_prev"]
    r0 = res["baseline_r_km"]
    util_mode = res["util_mode"]

    plt.figure()
    plt.plot(r, y_base, marker="o", label=f"Flip vs baseline r={r0:g} km")
    plt.plot(r, y_prev, marker="o", linestyle="--", label="Flip vs previous radius")
    plt.axvline(r0, linestyle=":")

    plt.xlabel("Proximity radius r (km)")
    plt.ylabel("Share of sites where winning facility type differs")
    plt.title(
        f"Experiment 1: Proximity stability vs radius "
        f"(util_mode={util_mode}, n={n_sites})"
    )

    plt.ylim(-0.02, 1.02)
    plt.grid(True)
    plt.axvline(
    r0,
    linestyle=":",
    label=r"Baseline radius $r_0 = 1$ km"
    )
    plt.legend()
    plt.show()


def plot_experiment1_winner_shares(res, n_sites):
    r = res["radii_km"]
    h = res["share_health"]
    s = res["share_school"]
    t = res["share_tie"]
    r0 = res["baseline_r_km"]
    util_mode = res["util_mode"]

    plt.figure()
    plt.plot(r, h, marker="o", label="health")
    plt.plot(r, s, marker="o", label="school")
    plt.plot(r, t, marker="o", label="tie")
    plt.axvline(r0, linestyle=":")
    plt.xlabel("Proximity radius r (km)")
    plt.ylabel("Share of sites")
    plt.title(f"Experiment 1: Winner shares vs radius (util_mode={util_mode}, n={n_sites})")
    plt.ylim(-0.02, 1.02)
    plt.grid(True)
    plt.legend()
    plt.show()


### Experiment 2: Are Wijks homogenous in voting behavior?

def experiment2_wijk_fullgrid(
    gdf,
    wijk_col="wijkcode",
    util_mode="norm",           # "raw", "frac", or "norm"
    pop_col="aantal_inwoners",
    eps=1e-9
):
    """
    For each wijk w:
      For each site s in w (every grid cell in wijk):
        run a wijk election among voters in w between health vs school.
      Aggregate within-wijk variation.

    Returns a pandas DataFrame with one row per wijk:
      n_cells
      p_health_win         = fraction of sites where health wins
      heterogeneity        = 2*min(p, 1-p)
      avg_margin_decisive  = mean |Vh - Vs| / (Vh + Vs) over sites with Vh+Vs>0
      avg_tie_share_total  = mean (total_w - Vh - Vs) / total_w  over sites
    """

    # Global expectations for normalization (Amsterdam-wide), computed once
    dH_all = gdf["d_health"].to_numpy(dtype=float)
    dS_all = gdf["d_school"].to_numpy(dtype=float)
    EH = float(np.mean(dH_all))
    ES = float(np.mean(dS_all))

    # Group row indices by wijk once (fast)
    wijk_to_idx = gdf.groupby(wijk_col).indices  # dict: wijk -> array of integer positions

    out_rows = []

    # Iterate wijk by wijk
    for wijk, idxs in wijk_to_idx.items():
        idxs = np.asarray(idxs, dtype=int)
        if idxs.size == 0:
            continue

        sub = gdf.iloc[idxs]  # one slice per wijk

        # Extract arrays once per wijk (avoid pandas in inner loop)
        geoms = sub.geometry
        w = sub[pop_col].to_numpy(dtype=float)

        dH = sub["d_health"].to_numpy(dtype=float)
        dS = sub["d_school"].to_numpy(dtype=float)

        n = idxs.size

        health_wins = 0
        decisive_margins = []
        tie_shares = []

        # Loop over every site (every cell) inside the wijk
        # For each proposed site, compute distances to all cells in the wijk (NOT all Amsterdam)
        for j in range(n):
            site_geom = geoms.iloc[j]
            d_site_km = (geoms.distance(site_geom) / 1000.0).to_numpy()

            # Agent-level utilities within this wijk electorate
            U_H_raw = np.maximum(0.0, dH - d_site_km)
            U_S_raw = np.maximum(0.0, dS - d_site_km)

            if util_mode == "raw":
                uh, us = U_H_raw, U_S_raw

            elif util_mode == "frac":
                U_H_frac = np.zeros_like(dH, dtype=float)
                U_S_frac = np.zeros_like(dS, dtype=float)
                np.divide((dH - d_site_km), dH, out=U_H_frac, where=(dH > 0))
                np.divide((dS - d_site_km), dS, out=U_S_frac, where=(dS > 0))
                uh = np.maximum(0.0, U_H_frac)
                us = np.maximum(0.0, U_S_frac)

            elif util_mode == "norm":
                uh = U_H_raw / (EH + eps)
                us = U_S_raw / (ES + eps)

            else:
                raise ValueError("util_mode must be 'raw', 'frac', or 'norm'")

            # Weighted majority within wijk
            vote_h = w[uh > us].sum()
            vote_s = w[us > uh].sum()
            total_w = w.sum()

            # Who wins?
            if vote_h > vote_s:
                health_wins += 1

            # Tie/abstention share among TOTAL population (includes uh==us voters)
            tie_share = (total_w - vote_h - vote_s) / total_w if total_w > 0 else np.nan
            tie_shares.append(tie_share)

            # Decisive margin (only among decisive voters)
            denom = (vote_h + vote_s)
            if denom > 0:
                decisive_margins.append(abs(vote_h - vote_s) / denom)

        p = health_wins / n
        hetero = 2.0 * min(p, 1.0 - p)

        out_rows.append({
            "wijk": wijk,
            "n_cells": int(n),
            "p_health_win": float(p),
            "heterogeneity": float(hetero),
            "avg_margin_decisive": float(np.mean(decisive_margins)) if decisive_margins else np.nan,
            "avg_tie_share_total": float(np.nanmean(tie_shares)) if tie_shares else np.nan,
        })

    return pd.DataFrame(out_rows).sort_values("heterogeneity", ascending=False).reset_index(drop=True)

def plot_wijk_heterogeneity_hist(df, util_mode="norm", bins=20):
    plt.figure()
    plt.hist(df["heterogeneity"].to_numpy(dtype=float), bins=bins)
    plt.xlabel(r"Wijk heterogeneity $H_w = 2\min(p_w, 1-p_w)$")
    plt.ylabel("Number of wijks")
    plt.title(f"Experiment 2: Wijk heterogeneity across proposal sites ({util_mode})")
    plt.grid(True)
    plt.show()

def plot_wijk_healthwin_hist(df, util_mode="norm", bins=20):
    plt.figure()
    plt.hist(df["p_health_win"].to_numpy(dtype=float), bins=bins)
    plt.xlabel(r"Fraction of sites in wijk where health wins ($p_w$)")
    plt.ylabel("Number of wijks")
    plt.title(f"Experiment 2: Wijk health-win share across proposal sites ({util_mode})")
    plt.grid(True)
    plt.show()



### Results 3: Fairness Comparisons Proximity vs Wijk

def run_fairness_grid(gdf, site_idxs):
    rows = []
    for electorate in ["prox", "wijk"]:
        for util_mode in ["raw", "norm"]:
            if electorate == "prox":
                out = simulate_year_proximity_given_sites_utilmode(gdf, site_idxs, r_km=1.0, util_mode=util_mode)
            else:
                out = simulate_year_wijk_given_sites_utilmode(gdf, site_idxs, util_mode=util_mode)

            rows.append({
                "electorate": electorate,
                "util_mode": util_mode,
                **out
            })
    df = pd.DataFrame(rows)
    # nice ordering
    df["electorate"] = pd.Categorical(df["electorate"], ["prox", "wijk"])
    df["util_mode"] = pd.Categorical(df["util_mode"], ["raw", "norm"])
    return df.sort_values(["electorate", "util_mode"]).reset_index(drop=True)


def deltas(df):
    # pivot to make subtraction easy
    p = df.pivot(index="electorate", columns="util_mode")

    # effect of normalization (norm - raw) within each electorate
    d_norm = (p["mean_gain"]["norm"] - p["mean_gain"]["raw"],
              p["worst_gain"]["norm"] - p["worst_gain"]["raw"],
              p["var_gain"]["norm"] - p["var_gain"]["raw"])
    # effect of electorate (wijk - prox) within each util mode
    q = df.pivot(index="util_mode", columns="electorate")
    d_wijk = (q["mean_gain"]["wijk"] - q["mean_gain"]["prox"],
              q["worst_gain"]["wijk"] - q["worst_gain"]["prox"],
              q["var_gain"]["wijk"] - q["var_gain"]["prox"])
    return d_norm, d_wijk

def plot_metric_bars(df, metric):
    # order: prox/raw, prox/norm, wijk/raw, wijk/norm
    df = df.copy().sort_values(["electorate", "util_mode"])
    labels = [f"{e}/{u}" for e,u in zip(df["electorate"], df["util_mode"])]
    y = df[metric].to_numpy()

    plt.figure()
    plt.bar(np.arange(len(y)), y)
    plt.xticks(np.arange(len(y)), labels, rotation=30, ha="right")
    plt.ylabel(metric)
    plt.title(f"Fairness comparison: {metric}")
    plt.grid(True, axis="y")
    plt.show()


if __name__ == "__main__":


    #Fixed Parameters
    BASE_DIR = Path.cwd()
    DATA_DIR = BASE_DIR / "data"
    AMSTERDAM_BBOX =(4.72, 52.28, 5.05, 52.43)


    ### Load Data
    #1. LOAD CBS (100x100m Grid) Data
    gdf_all = fetch_all_cbs_grid(year=2018, bbox=AMSTERDAM_BBOX, limit=1000)
    print(gdf_all.shape, gdf_all.crs)
    gdf_all = gdf_all.to_crs(28992)
    gdf_all = gdf_all[gdf_all["aantal_inwoners"] > 0].copy()
    gdf_all.to_parquet("data/cbs_100m_amsterdam_2018.parquet")

    gdf_all = gpd.read_parquet("data/cbs_100m_amsterdam_2018.parquet")

    len(gdf_all) #9407

    #Limit to Amsterdam boundaries
    # gdf_all = gpd.clip(gdf_all, amsterdam_boundary.to_crs(gdf_all.crs))


    #2. Load Wijk (Neighborhood) Data
    wijken = gpd.read_file(DATA_DIR / "wijkenbuurten_2024_v2.gpkg")  # or .shp
    wijken = wijken.to_crs(gdf.crs)

    print(wijken.columns)
    wijken_small = wijken[["wijkcode", "wijknaam", "geometry"]].copy()

    # work with centroids
    gdf_all_cent = gdf_all.copy()
    gdf_all_cent["geometry"] = gdf_all_cent.geometry.centroid

    # spatial join: centroid of grid cell is within wijk
    # We use the centroid to avoid cells being in multiple Wijk
    gdf_all_cent = gpd.sjoin(
    gdf_all_cent,
    wijken[["wijkcode", "geometry"]],
    how="left",
    predicate="within"
    ).drop(columns=["index_right"], errors="ignore")

    print("Grid cells:", len(gdf_all))
    print("Grid cells:", len(gdf_all_cent))
    
    print("Wijken matched (unique wijkcode):", gdf_all_cent["wijkcode"].nunique(dropna=True)) # 152 different neighborhoods
    print("Unmatched cells:", gdf_all_cent["wijkcode"].isna().sum())


    # Data manipulation:

    SENTINEL = -99997

    gdf = gdf_all_cent

    school_cols = [
        "dichtstbijzijnde_basisonderwijs_afstand_in_km",
        "dichtstbijzijnde_voortgezet_onderwijs_afstand_in_km",
        "dichtstbijzijnde_buitenschoolse_opvang_afstand_in_km",
    ]

    health_cols = [
        "dichtstbijzijnde_apotheek_afstand_in_km",
        "dichtstbijzijnde_huisartsenpost_afstand_in_km",
    ]

    gdf[school_cols + health_cols] = gdf[school_cols + health_cols].replace(SENTINEL, np.nan)

    gdf["d_school"] = gdf[school_cols].min(axis=1)
    gdf["d_health"] = gdf[health_cols].min(axis=1)

    gdf = gdf[gdf["aantal_inwoners"] > 0].copy()

    gdf = gdf[np.isfinite(gdf["d_school"]) & np.isfinite(gdf["d_health"])].copy()

    ##### Analysis

    print("Grid cells:", len(gdf)) #9407
    print("Rows after voter+valid filter:", len(gdf))
    print(gdf[["d_school","d_health"]].describe())

    site_idxs = choose_k_sites(gdf, k=100, seed=1)

    results = {}
    for util_mode in ["raw", "frac","norm"]:
        results[("prox", util_mode)] = simulate_year_proximity_given_sites_utilmode(gdf, site_idxs, r_km=1.0, util_mode=util_mode)
        results[("wijk", util_mode)] = simulate_year_wijk_given_sites_utilmode(gdf, site_idxs, util_mode=util_mode)

    for k, v in results.items():
        print(k, v)



    print(results[("prox","frac")]["built_health"] + results[("prox","frac")]["built_school"])
    # should be 10


    # RESULTS Experiments

    ### 1. Proximity's Stability over Distance Changes
    # How does the distance used to filter the Proximity electorate affect election outcomes?
    # Cool graphic: distance as x axis, % of sites that have different election results than 1km

    sample_size = 1000
    site_idxs = choose_k_sites(gdf, k=sample_size, seed=1)
    radii = np.linspace(0.2, 3.0, 15)

    res = experiment1_proximity_stability(gdf, site_idxs, radii_km=radii, baseline_r_km=1.0, util_mode="norm")
    plot_experiment1_flip_rates(res, n_sites = sample_size)
    plot_experiment1_winner_shares(res, n_sites = sample_size)



    ### 2. How homogenous are Wijks?
    # Q: Are agents in a wijk likely to vote the same?
    # Cool graphic: Histogram with % of wijk that goes to health as the x axis  
    # Q: Which Wijks are the most diverse?
    #   Find a few Wijks that are diverse and see if there is anything special about their shape


    df_wijk = experiment2_wijk_fullgrid(gdf, wijk_col="wijkcode", util_mode="norm")
    plot_wijk_heterogeneity_hist(df_wijk, util_mode="norm", bins=20)
    plot_wijk_healthwin_hist(df_wijk, util_mode="norm", bins=20)

    df_wijk.head(10)  # most heterogeneous wijks


    ### 3. Comparing Proximity vs Wijks under Fairness metric


    df_fair = run_fairness_grid(gdf, site_idxs)
    df_fair

    # View for paper
    cols = ["electorate", "util_mode", "mean_gain", "worst_gain", "var_gain",
        "built_health", "built_school"]
    # add your quantile columns here if present:
    # cols += ["bottom_decile_mean"] or ["q10", "q90", "gap_90_10"]

    paper_table = df_fair[cols]
    paper_table

    paper_table.to_csv(BASE_DIR / "results\\fairness_metric_2x2_table")

    # Bar chart
    plot_metric_bars(df_fair, "mean_gain")
    plot_metric_bars(df_fair, "var_gain")





    # #################################################

    # site_idxs = choose_k_sites(gdf, k=10, seed=1)
    # print(site_idxs)

    # print("PROX:", simulate_year_proximity_given_sites(gdf, site_idxs, r_km=0.5))
    # print("WIJK:", simulate_year_wijk_given_sites(gdf, site_idxs))


    # print("WIJK:", simulate_year_wijk(gdf, k=10, seed=1))

    # print("PROX:", simulate_year_proximity(gdf, k=10, r_km=1.0, seed=1))
    # print("WIJK:", simulate_year_wijk(gdf, k=10, seed=1))

    # mask_prox = electorate_proximity(gdf, r_km=1.0)

    # print(simulate_year_proximity(gdf, k=10, r_km=1.0, seed=1))

    # print(simulate_year_proximity(gdf, k=10, r_km=1.0, seed=1))
    # # Parameters

    # for r in [0.5, 1.0, 2.0]:
    #     mask = electorate_proximity(gdf, r)
    #     winner, vH, vS, turnout = weighted_majority_vote_two_alts(gdf, mask)
    #     print(f"r={r}km -> winner={winner} (H={vH:.0f}, S={vS:.0f}, pop={turnout:.0f})")

    

    # url = "https://api.pdok.nl/cbs/vierkantstatistieken100m/ogc/v1/collections/vierkant100/items"
    # params = {
    #     "f": "json",
    #     "jaarcode": 2018,
    #     "limit": 10,
    #     "bbox": "4.70,52.25,5.10,52.45",
    #     "bbox-crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84",
    #     "crs": "http://www.opengis.net/def/crs/OGC/1.3/CRS84",
    # }

    # r = requests.get(url, params=params, timeout=60)
    # print("status:", r.status_code)
    # print(r.text[:500])
    # print("final url:", r.url)

    # gdf10 = gpd.read_file(url)

    # print(gdf10.shape)
    # print(gdf10.crs)
    # print(gdf10.columns[:20])
    # print(gdf10.head(2))


    # bag_wfs_url = "https://api.data.amsterdam.nl/v1/wfs/"
    # bag_amsterdam = gpd.read_file(bag_wfs_url, layer="pand")

    # with open("data/bag_amsterdam.json") as f:
    # data = json.load(f)

    
    

    # BAG_FILE = DATA_DIR / "BAG_pand.gpkg"
    # GRID_FILE = DATA_DIR / "cbs_vk100_2022.gpkg"
    # YEAR = 2022


    # # Load Data


    # # Data Cleaning / Manipulation
    # # Remove Columns
    # # Add Wijk (Neighorhood)



    # layers = pyogrio.list_layers(GRID_FILE)
    # print(layers)
    # layer = layers[0][0]
    # gdf = gpd.read_file(GRID_FILE, layer=layer, rows=200)  # fast peek

    # print(gdf.head())
    # print(gdf.columns)
    # print(gdf.dtypes)
    # print("CRS:", gdf.crs)
    # print("Bounds:", gdf.total_bounds)  # minx, miny, maxx, maxy
    # print("Geometry type:", gdf.geom_type.value_counts().head())

    # minx, miny, maxx, maxy = gdf.total_bounds
    # corners = [geom.Point(minx, miny), geom.Point(maxx, maxy)]
    # corners_ll = gpd.GeoSeries(corners, crs=gdf.crs).to_crs(4326)

    # for i, p in enumerate(corners_ll):
    #     print(i, p.x, p.y)

    # bag, grid = load_data(BAG_FILE, GRID_FILE)
    # facilities = new_buildings_for_year(bag, YEAR)
    # sw = compute_nearest_distance(grid, facilities)