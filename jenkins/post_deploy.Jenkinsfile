// Triggered by the staging deploy job: smoke, then sanity if smoke is green.
pipeline {
    agent { dockerfile { filename 'Dockerfile'; args '--ipc=host' } }
    options { timestamps(); timeout(time: 60, unit: 'MINUTES') }
    parameters {
        string(name: 'MODULE', defaultValue: 'all', description: 'Deployed module, or all')
        string(name: 'TCMS_RUN_ID', defaultValue: '', description: 'Optional: report results to this TCMS run')
    }
    stages {
        stage('Smoke') {
            steps {
                withCredentials([file(credentialsId: 'sg-automation-env', variable: 'ENV_FILE')]) {
                    sh 'python -m sgauto run --env-file "$ENV_FILE" --suite smoke'
                }
            }
        }
        stage('Sanity') {
            steps {
                withCredentials([file(credentialsId: 'sg-automation-env', variable: 'ENV_FILE')]) {
                    sh 'python -m sgauto run --env-file "$ENV_FILE" --suite sanity --module "$MODULE"'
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
