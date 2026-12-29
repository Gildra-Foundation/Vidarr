BEGIN READ ONLY;
SET LOCAL statement_timeout='15s';
SET LOCAL max_parallel_workers_per_gather=0;
SELECT jsonb_build_object('build', b.version, 'source', encode(a.content_hash, 'hex'),
                         'tree', t.trait_tree_id, 'nodes', t.attributes->'nodes')
FROM catalog_class_trait_trees t
JOIN game_builds b ON b.id=t.build_id
JOIN catalog_source_artifacts a ON a.id=t.source_artifact_id AND a.build_id=b.id
WHERE b.product_id=1 AND b.version='12.1.0.69587' AND t.class_id=1
  AND a.source='raidbots' AND a.artifact_key='class-traits.json';
WITH nodes AS (
    SELECT row_id FROM catalog_db2_rows d JOIN game_builds b ON b.id=d.build_id
    WHERE b.product_id=1 AND b.version='12.1.0.69587'
      AND table_name='TraitNode' AND d.payload->>'TraitTreeID'='850'
)
SELECT json_build_array(encode(a.content_hash,'hex'), d.payload->>'LeftTraitNodeID',
                        d.payload->>'RightTraitNodeID', d.payload->>'Type')
FROM catalog_db2_rows d
JOIN game_builds b ON b.id=d.build_id
JOIN catalog_source_artifacts a ON a.id=d.source_artifact_id AND a.build_id=b.id
WHERE b.product_id=1 AND b.version='12.1.0.69587' AND table_name='TraitEdge'
  AND a.source='wago_tools' AND d.payload->>'LeftTraitNodeID' IN (SELECT row_id::text FROM nodes)
ORDER BY d.row_id;
SELECT json_build_array(encode(a.content_hash,'hex'), d.row_id, d.payload->>'Flags')
FROM catalog_db2_rows d
JOIN game_builds b ON b.id=d.build_id
JOIN catalog_source_artifacts a ON a.id=d.source_artifact_id AND a.build_id=b.id
WHERE b.product_id=1 AND b.version='12.1.0.69587' AND table_name='TraitNode'
  AND d.payload->>'TraitTreeID'='850' AND a.source='wago_tools'
ORDER BY d.row_id;
ROLLBACK;
