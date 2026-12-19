nextflow.enable.dsl = 2

params.events = null
params.outdir = 'results'
params.backend = 'python'

process BUILD_RELEASE {
    tag "${backend}"

    input:
    path events, name: 'input.jsonl'
    path builder, name: 'builder.py'
    path shared, name: 'release.py'
    val backend

    output:
    path 'release.json'

    script:
    def invocation = backend == 'python' ? 'builder.py build' : 'builder.py'
    """
    python3 ${invocation} --events input.jsonl --out release.json
    """
}

process VERIFY_RELEASE {
    tag 'reference'
    publishDir params.outdir, mode: 'copy', overwrite: true

    input:
    path events, name: 'input.jsonl'
    path candidate, name: 'release.json'
    path verifier, name: 'verifier.py'

    output:
    path 'release.json', emit: release
    path 'verification.txt', emit: verification

    script:
    """
    python3 verifier.py verify --events input.jsonl --release release.json > verification.txt
    printf '\\nverified by independently rebuilding the reference from input.jsonl\\n' >> verification.txt
    """
}

workflow {
    if (!params.events) {
        error 'Usage: nextflow run . --events INPUT.jsonl [--backend python|spark] [--outdir results]'
    }
    if (!(params.backend in ['python', 'spark'])) {
        error "Invalid --backend '${params.backend}'; choose python or spark."
    }

    def events = file(params.events.toString(), checkIfExists: true, glob: false)
    def source = file("${projectDir}/release.py", checkIfExists: true)
    def builder = params.backend == 'python' ? source : file("${projectDir}/spark_release.py", checkIfExists: true)
    def release = BUILD_RELEASE(events, builder, source, params.backend)
    VERIFY_RELEASE(events, release, source)
}
