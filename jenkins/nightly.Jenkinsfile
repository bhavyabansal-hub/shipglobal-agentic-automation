// Every night: nightly suite (regression + visual + locator health) with the agent report.
pipeline {
    agent { dockerfile { filename 'Dockerfile'; args '--ipc=host' } }
    triggers { cron('H 1 * * *') }
    options { timestamps(); timeout(time: 4, unit: 'HOURS') }
    stages {
        stage('Nightly') {
            steps {
                withCredentials([file(credentialsId: 'sg-automation-env', variable: 'ENV_FILE')]) {
                    sh 'python -m sgauto run --env-file "$ENV_FILE" --suite nightly --agent'
                }
            }
        }
    }
    post {
        always {
            junit allowEmptyResults: true, testResults: 'artifacts/**/*.xml'
            archiveArtifacts allowEmptyArchive: true, artifacts: 'artifacts/**'
        }
    }
}
