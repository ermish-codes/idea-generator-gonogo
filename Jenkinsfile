pipeline {
  agent any

  triggers {
    // Nightly evaluation run on the Kubernetes cluster (Guide §8.1)
    cron('H 2 * * *')
  }

  environment {
    REGISTRY       = credentials('container-registry-url')
    NAMESPACE      = 'idea-validator'
    SHORT_SHA      = "${env.GIT_COMMIT ? env.GIT_COMMIT.take(7) : 'local'}"
    IMAGE_TAG      = "${SHORT_SHA}-${env.BUILD_NUMBER}"
    KUBECONFIG     = credentials('k8s-cluster-kubeconfig')
  }

  options {
    disableConcurrentBuilds()
    timeout(time: 30, unit: 'MINUTES')
  }

  stages {
    stage('Checkout & Test') {
      steps {
        sh '''
          python3 -m pip install -r requirements.txt -r requirements-dev.txt
          ruff check services/tools services/scouts services/kb services/analyst services/scorer jobs/ingestion eval/retrieval tests
          pytest --import-mode=importlib -v eval/retrieval services/tools services/scouts services/kb services/analyst services/scorer jobs/ingestion jobs/finetune tests
        '''
      }
    }

    stage('Build & Tag Images by SHA') {
      steps {
        sh '''
          for svc in tools scouts kb analyst scorer verdict gateway; do
            docker build -f "services/${svc}/Dockerfile" -t "${REGISTRY}/idea-validator-${svc}:${IMAGE_TAG}" .
          done
          docker build -f "jobs/ingestion/Dockerfile" -t "${REGISTRY}/idea-validator-ingestion:${IMAGE_TAG}" .
          docker build -f "services/ui/Dockerfile" -t "${REGISTRY}/idea-validator-ui:${IMAGE_TAG}" ./services/ui
        '''
      }
    }

    stage('Trivy Security Scan') {
      steps {
        sh '''
          for svc in tools scouts kb analyst scorer ingestion verdict gateway ui; do
            trivy image --severity CRITICAL --exit-code 1 --ignore-unfixed "${REGISTRY}/idea-validator-${svc}:${IMAGE_TAG}"
          done
        '''
      }
    }

    stage('Push Images') {
      steps {
        withCredentials([usernamePassword(credentialsId: 'registry-auth', usernameVariable: 'REG_USER', passwordVariable: 'REG_PASS')]) {
          sh '''
            echo "${REG_PASS}" | docker login "${REGISTRY}" -u "${REG_USER}" --password-stdin
            for svc in tools scouts kb analyst scorer ingestion verdict gateway ui; do
              docker push "${REGISTRY}/idea-validator-${svc}:${IMAGE_TAG}"
            done
          '''
        }
      }
    }

    stage('Deploy to Kubernetes') {
      steps {
        sh '''
          kubectl apply -f k8s/00-namespace.yaml
          kubectl apply -f k8s/01-configmaps.yaml
          kubectl apply -f k8s/03-statefulsets.yaml
          kubectl apply -f k8s/04-deployments.yaml
          kubectl apply -f k8s/05-jobs-cronjobs.yaml
          kubectl apply -f k8s/06-hpa-ingress.yaml
          kubectl apply -f k8s/07-networkpolicy.yaml

          for svc in tools scouts kb analyst scorer verdict gateway ui; do
            kubectl -n "${NAMESPACE}" set image "deployment/${svc}" "${svc}=${REGISTRY}/idea-validator-${svc}:${IMAGE_TAG}"
            kubectl -n "${NAMESPACE}" rollout status "deployment/${svc}" --timeout=180s
          done
        '''
      }
    }

    stage('Smoke Test') {
      steps {
        sh 'bash scripts/smoke_test.sh'
      }
    }

    stage('Evaluation Job Gate') {
      steps {
        sh 'bash scripts/check_eval.sh'
      }
    }
  }

  post {
    failure {
      echo 'Pipeline failed — rolling back all updated deployments and halting promotion.'
      sh '''
        for svc in tools scouts kb analyst scorer verdict gateway ui; do
          kubectl -n "${NAMESPACE}" rollout undo "deployment/${svc}" || true
          kubectl -n "${NAMESPACE}" rollout status "deployment/${svc}" --timeout=120s || true
        done
      '''
    }
  }
}
