// PR / branch pipeline: quality gate first, then (optionally) a suite.
// Other pipelines: jenkins/post_deploy.Jenkinsfile, jenkins/nightly.Jenkinsfile, jenkins/load.Jenkinsfile
// Credentials (Jenkins store): 'sg-automation-env' = secret file with the .env content,
//                              SonarQube server configured as 'sonarqube'.
pipeline {
    agent none
    options {
        timestamps()
        timeout(time: 90, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '30'))
    }
    parameters {
        choice(name: 'SUITE', choices: ['none', 'smoke', 'sanity', 'regression'], description: 'Suite to run after the quality gate')
        choice(name: 'BROWSER', choices: ['chromium', 'msedge', 'firefox', 'webkit'], description: 'Browser')
        string(name: 'CASE_IDS', defaultValue: '', description: 'Optional TCMS case ids (comma list) instead of a suite')
    }
    stages {
        stage('Build + quality') {
            agent { dockerfile { filename 'Dockerfile'; args '--ipc=host' } }
            stages {
                stage('Lint') {
                    steps {
                        sh 'ruff check .'
                        sh 'ruff format --check .'
                    }
                }
                stage('Types') { steps { sh 'mypy' } }
                stage('Architecture rules') { steps { sh 'lint-imports' } }
                stage('Framework unit tests') {
                    steps {
                        sh 'mkdir -p artifacts && pytest tests/unit --junitxml=artifacts/unit.xml --cov --cov-report=xml:artifacts/coverage.xml'
                        stash name: 'reports', includes: 'artifacts/**'
                    }
                }
                stage('Suite') {
                    when { expression { params.SUITE != 'none' || params.CASE_IDS?.trim() } }
                    steps {
                        withCredentials([file(credentialsId: 'sg-automation-env', variable: 'ENV_FILE')]) {
                            sh '''
                              python -m sgauto run --env-file "$ENV_FILE" --browser "$BROWSER" \
                                ${CASE_IDS:+--cases "$CASE_IDS"} ${CASE_IDS:---suite "$SUITE"}
                            '''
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
        stage('SonarQube') {
            agent { docker { image 'sonarsource/sonar-scanner-cli:latest' } }
            steps {
                unstash 'reports'
                withSonarQubeEnv('sonarqube') { sh 'sonar-scanner' }
            }
        }
        stage('Quality gate') {
            agent none
            steps { timeout(time: 10, unit: 'MINUTES') { waitForQualityGate abortPipeline: true } }
        }
    }
}
