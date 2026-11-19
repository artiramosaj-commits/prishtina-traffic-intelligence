-- Prishtina Traffic: import only OSM road ways and traffic-control nodes.
-- OSM data is © OpenStreetMap contributors, ODbL 1.0.
-- osm2pgsql adds way_id and node_id automatically for these table helpers.

local road_ways = osm2pgsql.define_way_table('road_ways', {
    { column = 'tags', type = 'jsonb' },
    { column = 'geom', type = 'linestring', projection = 4326, not_null = true },
})

local traffic_points = osm2pgsql.define_node_table('traffic_control_nodes', {
    { column = 'tags', type = 'jsonb' },
    { column = 'geom', type = 'point', projection = 4326, not_null = true },
})

local routable_highways = {
    motorway = true,
    motorway_link = true,
    trunk = true,
    trunk_link = true,
    primary = true,
    primary_link = true,
    secondary = true,
    secondary_link = true,
    tertiary = true,
    tertiary_link = true,
    unclassified = true,
    residential = true,
    living_street = true,
    service = true,
    road = true,
    track = true,
}

function osm2pgsql.process_way(object)
    local highway = object.tags.highway
    if not highway or not routable_highways[highway] then
        return
    end

    local geometry = object:as_linestring()
    if not geometry then
        return
    end

    road_ways:insert({
        tags = object.tags,
        geom = geometry,
    })
end

function osm2pgsql.process_node(object)
    local tags = object.tags
    local is_signal = tags.highway == 'traffic_signals'
    local is_crossing = tags.highway == 'crossing' or tags.crossing ~= nil
    local is_traffic_calming = tags.traffic_calming ~= nil

    if not (is_signal or is_crossing or is_traffic_calming) then
        return
    end

    local geometry = object:as_point()
    if not geometry then
        return
    end

    traffic_points:insert({
        tags = tags,
        geom = geometry,
    })
end
