// Manual: Locust load test with a profile from config/load/profiles.yaml.
pipeline {
    agent { dockerfile { filename 'Dockerfile'; args '--ipc=host' } }
    options { timestamps(); timeout(time: 2, unit: 'HOURS') }
    parameters { choice(name: 'PROFILE', choices: ['light', 'normal', 'peak'], description: 'Load profile') }
    stages {
        stage('Load') {
            steps {
                withCredentials([file(credentialsId: 'sg-automation-env', variable: 'ENV_FILE')]) {
                    sh 'python -m sgauto load --env-file "$ENV_FILE" --profile "$PROFILE"'
                }
            }
        }
    }
    post { always { archiveArtifacts allowEmptyArchive: true, artifacts: 'artifacts/**' } }
}
